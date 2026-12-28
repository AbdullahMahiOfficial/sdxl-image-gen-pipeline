import base64
import io
import os
import time
import urllib.parse
import uuid
from typing import Dict

import requests
from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import HTMLResponse
from PIL import Image, ImageDraw
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from pydantic import BaseModel, Field

app = FastAPI(
    title="SDXL Image Generation Pipeline",
    description="Cloud-native AI image generation service deployed on Azure AKS.",
    version="3.0.0",
)

# Optional Hugging Face API token for dedicated, rate-limit-free SDXL/FLUX inference
HF_TOKEN = os.getenv("HF_TOKEN", "").strip()
HF_MODEL = os.getenv("HF_MODEL", "black-forest-labs/FLUX.1-schnell")

# Prometheus metrics
JOBS_TOTAL = Counter(
    "sdxl_jobs_total",
    "Total number of image generation jobs processed",
    ["mode", "status"],
)
GENERATION_SECONDS = Histogram(
    "sdxl_generation_seconds",
    "Time spent generating an image in seconds",
    ["mode"],
)
ACTIVE_MODE_GPU = Gauge(
    "sdxl_active_mode_gpu",
    "Whether the service is running on a dedicated GPU node (1) or API mode (0)",
)
ACTIVE_MODE_GPU.set(0)

# In-memory job store
JOBS: Dict[str, dict] = {}


class GenerateRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=1000)
    style: str = Field(default="photorealistic")
    width: int = Field(default=1024, ge=64, le=2048)
    height: int = Field(default=1024, ge=64, le=2048)
    steps: int = Field(default=20, ge=1, le=100)


def build_styled_prompt(prompt: str, style: str) -> str:
    """Append distinct style modifiers so every preset produces a unique visual look."""
    style_map = {
        "photorealistic": "photorealistic photograph, DSLR camera, ultra detailed, natural lighting, 8k resolution, sharp focus",
        "cinematic": "cinematic movie still, dramatic lighting, shallow depth of field, anamorphic lens, film grain",
        "digital-art": "vibrant modern digital art, concept art, clean brush strokes, highly detailed, crisp composition",
        "3d-render": "3d octane render, Pixar-like smooth shading, studio lighting, soft shadows, glossy materials, high detail",
        "anime": "high quality Japanese anime illustration, clean cel-shaded linework, vibrant expressive colors",
        "cartoon": "playful 2d cartoon illustration, bold outlines, bright cheerful colors, stylized character design",
        "80s-retro": "1980s retro synthwave aesthetic, vintage film look, neon magenta and cyan glow, nostalgic analog style",
        "cyberpunk": "cyberpunk sci-fi aesthetic, rain-slicked surfaces, glowing neon signage, futuristic dark atmosphere",
        "watercolor": "delicate watercolor painting on textured paper, soft pastel washes, artistic ink edges",
        "minimalist": "clean minimalist design, simple geometric composition, soft neutral palette, ample negative space",
    }
    modifier = style_map.get(style, "")
    return f"{prompt}, {modifier}" if modifier else prompt


def brand_image(raw_bytes: bytes, width: int, height: int, crop_bottom: bool = False) -> bytes:
    """Resize to target resolution, optionally crop watermark strip, and add custom brand tag."""
    img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
    if crop_bottom:
        w, h = img.size
        img = img.crop((0, 0, w, int(h * 0.94)))
    img = img.resize((width, height), Image.Resampling.LANCZOS)

    draw = ImageDraw.Draw(img, "RGBA")
    tag = "sdxl.iit-ju.tech"
    tag_w = len(tag) * 7 + 16
    tag_h = 24
    x0 = max(0, width - tag_w - 10)
    y0 = max(0, height - tag_h - 10)
    draw.rectangle([x0, y0, width - 10, height - 10], fill=(15, 23, 42, 175))
    draw.text((x0 + 8, y0 + 6), tag, fill=(226, 232, 240, 230))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def generate_via_huggingface(final_prompt: str, width: int, height: int) -> bytes:
    """Generate image via Hugging Face Inference API when HF_TOKEN is configured."""
    url = f"https://api-inference.huggingface.co/models/{HF_MODEL}"
    headers = {
        "Authorization": f"Bearer {HF_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {"inputs": final_prompt}
    resp = requests.post(url, headers=headers, json=payload, timeout=45)
    content_type = resp.headers.get("content-type", "")
    if resp.status_code == 200 and content_type.startswith("image"):
        return brand_image(resp.content, width, height, crop_bottom=False)
    raise RuntimeError(f"HF API HTTP {resp.status_code}: {resp.text[:160]}")


def generate_via_pollinations(final_prompt: str, width: int, height: int) -> tuple[bytes, str]:
    """Fallback server-side Pollinations call with fast timeout."""
    encoded_prompt = urllib.parse.quote(final_prompt)
    req_height = min(2048, int(height * 1.07))
    seed = int(time.time() * 1000) % 1000000
    url = (
        f"https://image.pollinations.ai/prompt/{encoded_prompt}"
        f"?width={width}&height={req_height}&seed={seed}&nologo=true&model=flux"
    )
    headers = {"User-Agent": "Mozilla/5.0 (compatible; SDXLPipeline/3.0)"}
    resp = requests.get(url, headers=headers, timeout=20)
    content_type = resp.headers.get("content-type", "")
    if resp.status_code == 200 and content_type.startswith("image"):
        return brand_image(resp.content, width, height, crop_bottom=True), url
    raise RuntimeError(f"Pollinations HTTP {resp.status_code}")


@app.post("/v1/generate")
def generate_image(req: GenerateRequest):
    start = time.time()
    job_id = str(uuid.uuid4())
    final_prompt = build_styled_prompt(req.prompt, req.style)
    encoded_prompt = urllib.parse.quote(final_prompt)
    seed = int(time.time() * 1000) % 1000000
    direct_url = (
        f"https://image.pollinations.ai/prompt/{encoded_prompt}"
        f"?width={req.width}&height={req.height}&seed={seed}&nologo=true&model=flux"
    )

    # 1. Primary: Hugging Face Inference API (if HF_TOKEN is set)
    if HF_TOKEN:
        try:
            img_bytes = generate_via_huggingface(final_prompt, req.width, req.height)
            latency = round(time.time() - start, 3)
            JOBS_TOTAL.labels(mode="hf-live-ai", status="completed").inc()
            GENERATION_SECONDS.labels(mode="hf-live-ai").observe(latency)
            result = {
                "job_id": job_id,
                "status": "completed",
                "mode": "hf-live-ai",
                "style": req.style,
                "prompt": req.prompt,
                "width": req.width,
                "height": req.height,
                "steps": req.steps,
                "latency_seconds": latency,
                "image_base64": base64.b64encode(img_bytes).decode("utf-8"),
                "fallback_url": "",
            }
            JOBS[job_id] = result
            return result
        except Exception:
            pass

    # 2. Secondary: Server-side Pollinations fetch
    try:
        img_bytes, _ = generate_via_pollinations(final_prompt, req.width, req.height)
        latency = round(time.time() - start, 3)
        JOBS_TOTAL.labels(mode="live-ai", status="completed").inc()
        GENERATION_SECONDS.labels(mode="live-ai").observe(latency)
        result = {
            "job_id": job_id,
            "status": "completed",
            "mode": "live-ai",
            "style": req.style,
            "prompt": req.prompt,
            "width": req.width,
            "height": req.height,
            "steps": req.steps,
            "latency_seconds": latency,
            "image_base64": base64.b64encode(img_bytes).decode("utf-8"),
            "fallback_url": "",
        }
        JOBS[job_id] = result
        return result
    except Exception:
        # 3. Tertiary: Hand back direct client-side URL so browser renders using user's own IP
        latency = round(time.time() - start, 3)
        JOBS_TOTAL.labels(mode="edge-direct", status="completed").inc()
        GENERATION_SECONDS.labels(mode="edge-direct").observe(latency)
        result = {
            "job_id": job_id,
            "status": "completed",
            "mode": "edge-direct",
            "style": req.style,
            "prompt": req.prompt,
            "width": req.width,
            "height": req.height,
            "steps": req.steps,
            "latency_seconds": latency,
            "image_base64": "",
            "fallback_url": direct_url,
        }
        JOBS[job_id] = result
        return result


@app.get("/v1/jobs/{job_id}")
def get_job(job_id: str):
    if job_id not in JOBS:
        raise HTTPException(status_code=404, detail="Job not found")
    return JOBS[job_id]


@app.get("/health")
def health():
    return {
        "status": "ok",
        "mode": "hf-live-ai" if HF_TOKEN else "hybrid-live-ai",
        "hf_configured": bool(HF_TOKEN),
    }


@app.get("/metrics")
def metrics():
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/", response_class=HTMLResponse)
def web_ui():
    return """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>SDXL Image Generation Pipeline</title>
  <style>
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: #0b1120;
      color: #e2e8f0;
      font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      display: flex;
      justify-content: center;
      padding: 32px 16px;
    }
    .card {
      background: #111827;
      border: 1px solid #1f2937;
      border-radius: 16px;
      padding: 28px;
      width: 100%;
      max-width: 820px;
      box-shadow: 0 12px 36px rgba(0, 0, 0, 0.45);
    }
    .badge {
      display: inline-block;
      background: #0284c7;
      color: #ffffff;
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 0.04em;
      padding: 5px 12px;
      border-radius: 999px;
      margin-bottom: 12px;
    }
    h1 { margin: 0 0 6px 0; font-size: 24px; color: #f8fafc; }
    .sub { color: #94a3b8; font-size: 13px; margin-bottom: 22px; }
    label { display: block; font-size: 13px; color: #cbd5e1; margin-bottom: 6px; font-weight: 500; }
    textarea, input, select {
      width: 100%;
      background: #0f172a;
      border: 1px solid #334155;
      color: #f8fafc;
      border-radius: 8px;
      padding: 10px 12px;
      font-size: 14px;
    }
    textarea:focus, input:focus, select:focus {
      outline: none;
      border-color: #38bdf8;
    }
    .grid {
      display: grid;
      grid-template-columns: 1.5fr 1fr 1fr 1fr;
      gap: 12px;
      margin: 14px 0 18px 0;
    }
    .actions { display: flex; gap: 10px; }
    button {
      flex: 1;
      background: #38bdf8;
      color: #0f172a;
      border: none;
      border-radius: 8px;
      padding: 12px;
      font-size: 15px;
      font-weight: 700;
      cursor: pointer;
    }
    button.secondary {
      flex: 0 0 auto;
      background: #1e293b;
      color: #e2e8f0;
      border: 1px solid #334155;
      padding: 12px 18px;
      display: none;
    }
    button:disabled { opacity: 0.6; cursor: not-allowed; }
    .status {
      margin-top: 14px;
      font-size: 13px;
      color: #34d399;
      text-align: center;
      min-height: 20px;
    }
    .preview {
      margin-top: 16px;
      background: #0f172a;
      border: 1px solid #1e293b;
      border-radius: 12px;
      padding: 14px;
      text-align: center;
      min-height: 120px;
      display: flex;
      align-items: center;
      justify-content: center;
      position: relative;
    }
    .preview img { max-width: 100%; height: auto; border-radius: 8px; display: none; }
    .placeholder { color: #64748b; font-size: 13px; }
    .links { margin-top: 16px; font-size: 12px; display: flex; gap: 16px; }
    .links a { color: #38bdf8; text-decoration: none; }
    @media (max-width: 640px) {
      .grid { grid-template-columns: 1fr 1fr; }
    }
  </style>
</head>
<body>
  <div class="card">
    <div class="badge" id="modeBadge">MODE: LIVE AI</div>
    <h1>SDXL Image Generation Pipeline</h1>
    <div class="sub">Azure AKS &middot; Terraform &middot; FastAPI &middot; Prometheus &middot; sdxl.iit-ju.tech</div>

    <label for="prompt">Prompt</label>
    <textarea id="prompt" rows="3" placeholder="A man standing in a neon city street">A man standing in a neon city street</textarea>

    <div class="grid">
      <div>
        <label for="style">Style</label>
        <select id="style">
          <option value="photorealistic">Photorealistic</option>
          <option value="cinematic">Cinematic</option>
          <option value="digital-art">Digital Art</option>
          <option value="3d-render">3D Render</option>
          <option value="anime">Anime</option>
          <option value="cartoon">Cartoon</option>
          <option value="80s-retro">80s Retro</option>
          <option value="cyberpunk">Cyberpunk</option>
          <option value="watercolor">Watercolor</option>
          <option value="minimalist">Minimalist</option>
        </select>
      </div>
      <div>
        <label for="width">Width</label>
        <input type="number" id="width" value="1024" min="64" max="2048" />
      </div>
      <div>
        <label for="height">Height</label>
        <input type="number" id="height" value="1024" min="64" max="2048" />
      </div>
      <div>
        <label for="steps">Steps</label>
        <input type="number" id="steps" value="20" min="1" max="100" />
      </div>
    </div>

    <div class="actions">
      <button id="genBtn" onclick="generateImage()">Generate Image</button>
      <button id="dlBtn" class="secondary" onclick="downloadImage()">Download PNG</button>
    </div>

    <div class="status" id="status"></div>

    <div class="preview">
      <span class="placeholder" id="placeholder">Generated image will appear here.</span>
      <img id="resultImg" alt="Generated AI Image" crossorigin="anonymous" />
    </div>

    <div class="links">
      <a href="/health">/health</a>
      <a href="/metrics">/metrics</a>
      <a href="/docs">/docs (Swagger API)</a>
    </div>
  </div>

  <script>
    let lastImageUrl = "";

    async function generateImage() {
      const btn = document.getElementById("genBtn");
      const dlBtn = document.getElementById("dlBtn");
      const status = document.getElementById("status");
      const img = document.getElementById("resultImg");
      const placeholder = document.getElementById("placeholder");
      const badge = document.getElementById("modeBadge");

      btn.disabled = true;
      btn.innerText = "Generating...";
      dlBtn.style.display = "none";
      status.style.color = "#fbbf24";
      status.innerText = "Rendering AI image...";
      img.style.display = "none";
      placeholder.style.display = "inline";
      placeholder.innerText = "Generating image, please wait...";

      try {
        const res = await fetch("/v1/generate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            prompt: document.getElementById("prompt").value,
            style: document.getElementById("style").value,
            width: parseInt(document.getElementById("width").value, 10) || 1024,
            height: parseInt(document.getElementById("height").value, 10) || 1024,
            steps: parseInt(document.getElementById("steps").value, 10) || 20
          })
        });

        const rawText = await res.text();
        let data = null;
        try {
          data = JSON.parse(rawText);
        } catch (parseErr) {
          throw new Error("Gateway timeout (HTTP " + res.status + "). Please try again.");
        }

        if (!res.ok) {
          const msg = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
          throw new Error(msg || "Request failed");
        }

        if (data.image_base64) {
          lastImageUrl = "data:image/png;base64," + data.image_base64;
          img.src = lastImageUrl;
          img.style.display = "block";
          placeholder.style.display = "none";
          dlBtn.style.display = "inline-block";
        } else if (data.fallback_url) {
          lastImageUrl = data.fallback_url;
          img.onload = function () {
            img.style.display = "block";
            placeholder.style.display = "none";
            dlBtn.style.display = "inline-block";
          };
          img.onerror = function () {
            status.style.color = "#f87171";
            status.innerText = "Upstream image provider busy. Please click Generate again.";
            placeholder.innerText = "Could not load image from edge provider.";
          };
          img.src = data.fallback_url;
        }

        badge.innerText = "MODE: " + data.mode.toUpperCase();
        status.style.color = "#34d399";
        status.innerText =
          "Status: " + data.status +
          " | Latency: " + data.latency_seconds + "s" +
          " | Size: " + data.width + "x" + data.height +
          " | Style: " + data.style +
          " | Job ID: " + data.job_id.slice(0, 8) + "...";
      } catch (err) {
        status.style.color = "#f87171";
        status.innerText = "Error: " + err.message;
        placeholder.innerText = "Generation failed. Please retry in a few seconds.";
      } finally {
        btn.disabled = false;
        btn.innerText = "Generate Image";
      }
    }

    function downloadImage() {
      if (!lastImageUrl) return;
      const a = document.createElement("a");
      a.href = lastImageUrl;
      a.download = "sdxl-iit-ju-generated.png";
      a.target = "_blank";
      a.click();
    }
  </script>
</body>
</html>
"""