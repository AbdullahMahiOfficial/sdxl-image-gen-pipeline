import base64
import io
import os
import time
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
    description="Enterprise AI image generation service on Azure AKS powered by Azure OpenAI DALL-E 3.",
    version="4.0.0",
)

# Azure OpenAI configuration (injected via Kubernetes environment variables)
AZURE_OPENAI_ENDPOINT = os.getenv("AZURE_OPENAI_ENDPOINT", "").rstrip("/")
AZURE_OPENAI_API_KEY = os.getenv("AZURE_OPENAI_API_KEY", "").strip()
AZURE_OPENAI_DEPLOYMENT = os.getenv("AZURE_OPENAI_DEPLOYMENT", "dall-e-3").strip()
AZURE_OPENAI_API_VERSION = os.getenv("AZURE_OPENAI_API_VERSION", "2024-02-01").strip()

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
ACTIVE_MODE_AZURE_AI = Gauge(
    "sdxl_active_mode_azure_ai",
    "Whether Azure OpenAI DALL-E 3 is configured (1) or not (0)",
)
ACTIVE_MODE_AZURE_AI.set(1 if (AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY) else 0)

JOBS: Dict[str, dict] = {}


class GenerateRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=1000)
    style: str = Field(default="photorealistic")
    size: str = Field(default="1024x1024")
    quality: str = Field(default="standard")


def build_styled_prompt(prompt: str, style: str) -> str:
    """Apply clear style instructions so every preset produces a distinctly different image."""
    style_map = {
        "photorealistic": "Photorealistic DSLR photograph, natural lighting, ultra detailed, sharp focus, 8k.",
        "cinematic": "Cinematic movie still, dramatic lighting, shallow depth of field, anamorphic lens, rich film color grading.",
        "digital-art": "Vibrant modern digital art, crisp brush strokes, concept art quality, rich colors.",
        "3d-render": "High-end 3D render, smooth shading, studio lighting, soft global illumination, glossy materials.",
        "anime": "High quality Japanese anime illustration, clean cel-shaded linework, vibrant expressive colors.",
        "cartoon": "Playful 2D cartoon illustration, bold clean outlines, bright cheerful colors, stylized shapes.",
        "80s-retro": "1980s retro synthwave aesthetic, vintage film grain, neon magenta and cyan glow, nostalgic style.",
        "cyberpunk": "Cyberpunk sci-fi aesthetic, rain-slicked reflections, glowing neon lights, futuristic atmosphere.",
        "watercolor": "Delicate watercolor painting on textured paper, soft pastel washes, artistic hand-painted edges.",
        "minimalist": "Clean minimalist composition, simple geometric balance, soft neutral palette, ample negative space.",
    }
    modifier = style_map.get(style, "")
    return f"{prompt}. Style: {modifier}" if modifier else prompt


def brand_image(raw_bytes: bytes) -> bytes:
    """Add subtle custom domain badge without cropping or altering the image."""
    img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
    width, height = img.size
    draw = ImageDraw.Draw(img, "RGBA")
    tag = "sdxl.iit-ju.tech"
    tag_w = len(tag) * 7 + 16
    tag_h = 24
    x0 = max(0, width - tag_w - 12)
    y0 = max(0, height - tag_h - 12)
    draw.rectangle([x0, y0, width - 12, height - 12], fill=(15, 23, 42, 180))
    draw.text((x0 + 8, y0 + 6), tag, fill=(226, 232, 240, 235))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def generate_via_azure_openai(final_prompt: str, size: str, quality: str) -> bytes:
    """Call Azure OpenAI DALL-E 3 endpoint and return branded PNG bytes."""
    if not AZURE_OPENAI_ENDPOINT or not AZURE_OPENAI_API_KEY:
        raise RuntimeError(
            "Azure OpenAI is not configured yet. Set AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY."
        )

    allowed_sizes = {"1024x1024", "1792x1024", "1024x1792"}
    safe_size = size if size in allowed_sizes else "1024x1024"
    safe_quality = quality if quality in {"standard", "hd"} else "standard"

    url = (
        f"{AZURE_OPENAI_ENDPOINT}/openai/deployments/{AZURE_OPENAI_DEPLOYMENT}"
        f"/images/generations?api-version={AZURE_OPENAI_API_VERSION}"
    )
    headers = {
        "api-key": AZURE_OPENAI_API_KEY,
        "Content-Type": "application/json",
    }
    payload = {
        "prompt": final_prompt,
        "size": safe_size,
        "quality": safe_quality,
        "n": 1,
        "response_format": "b64_json",
    }
    resp = requests.post(url, headers=headers, json=payload, timeout=90)
    if resp.status_code != 200:
        raise RuntimeError(f"Azure OpenAI HTTP {resp.status_code}: {resp.text[:300]}")

    data = resp.json()
    b64_raw = data["data"][0]["b64_json"]
    raw_bytes = base64.b64decode(b64_raw)
    return brand_image(raw_bytes)


@app.post("/v1/generate")
def generate_image(req: GenerateRequest):
    start = time.time()
    job_id = str(uuid.uuid4())
    final_prompt = build_styled_prompt(req.prompt, req.style)

    try:
        img_bytes = generate_via_azure_openai(final_prompt, req.size, req.quality)
        latency = round(time.time() - start, 3)

        JOBS_TOTAL.labels(mode="azure-dalle3", status="completed").inc()
        GENERATION_SECONDS.labels(mode="azure-dalle3").observe(latency)

        result = {
            "job_id": job_id,
            "status": "completed",
            "mode": "azure-dalle3",
            "style": req.style,
            "prompt": req.prompt,
            "size": req.size,
            "quality": req.quality,
            "latency_seconds": latency,
            "image_base64": base64.b64encode(img_bytes).decode("utf-8"),
        }
        JOBS[job_id] = result
        return result
    except Exception as exc:
        JOBS_TOTAL.labels(mode="azure-dalle3", status="failed").inc()
        raise HTTPException(status_code=502, detail=str(exc))


@app.get("/v1/jobs/{job_id}")
def get_job(job_id: str):
    if job_id not in JOBS:
        raise HTTPException(status_code=404, detail="Job not found")
    return JOBS[job_id]


@app.get("/health")
def health():
    return {
        "status": "ok",
        "mode": "azure-dalle3",
        "configured": bool(AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY),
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
      max-width: 860px;
      box-shadow: 0 12px 36px rgba(0, 0, 0, 0.45);
    }
    .badge {
      display: inline-block;
      background: #16a34a;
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
    textarea, select {
      width: 100%;
      background: #0f172a;
      border: 1px solid #334155;
      color: #f8fafc;
      border-radius: 8px;
      padding: 10px 12px;
      font-size: 14px;
    }
    .grid {
      display: grid;
      grid-template-columns: 1.5fr 1fr 1fr;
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
      min-height: 140px;
      display: flex;
      align-items: center;
      justify-content: center;
    }
    .preview img { max-width: 100%; height: auto; border-radius: 8px; display: none; }
    .placeholder { color: #64748b; font-size: 13px; }
    .links { margin-top: 16px; font-size: 12px; display: flex; gap: 16px; }
    .links a { color: #38bdf8; text-decoration: none; }
  </style>
</head>
<body>
  <div class="card">
    <div class="badge" id="modeBadge">MODE: AZURE OPENAI DALL-E 3</div>
    <h1>SDXL Image Generation Pipeline</h1>
    <div class="sub">Azure AKS &middot; Azure OpenAI &middot; Terraform &middot; FastAPI &middot; Prometheus &middot; sdxl.iit-ju.tech</div>

    <label for="prompt">Prompt</label>
    <textarea id="prompt" rows="3" placeholder="A cute cat sitting on a wooden table">A cute cat sitting on a wooden table</textarea>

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
        <label for="size">Resolution</label>
        <select id="size">
          <option value="1024x1024">1024 x 1024 (Square)</option>
          <option value="1792x1024">1792 x 1024 (Landscape)</option>
          <option value="1024x1792">1024 x 1792 (Portrait)</option>
        </select>
      </div>
      <div>
        <label for="quality">Quality</label>
        <select id="quality">
          <option value="standard">Standard</option>
          <option value="hd">HD</option>
        </select>
      </div>
    </div>

    <div class="actions">
      <button id="genBtn" onclick="generateImage()">Generate Image</button>
      <button id="dlBtn" class="secondary" onclick="downloadImage()">Download PNG</button>
    </div>

    <div class="status" id="status"></div>

    <div class="preview">
      <span class="placeholder" id="placeholder">Generated image will appear here.</span>
      <img id="resultImg" alt="Generated AI Image" />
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

      btn.disabled = true;
      btn.innerText = "Generating on Azure AI...";
      dlBtn.style.display = "none";
      status.style.color = "#fbbf24";
      status.innerText = "Sending prompt to Azure OpenAI DALL-E 3...";
      img.style.display = "none";
      placeholder.style.display = "inline";
      placeholder.innerText = "Rendering high-resolution image...";

      try {
        const res = await fetch("/v1/generate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            prompt: document.getElementById("prompt").value,
            style: document.getElementById("style").value,
            size: document.getElementById("size").value,
            quality: document.getElementById("quality").value
          })
        });

        const rawText = await res.text();
        let data = null;
        try {
          data = JSON.parse(rawText);
        } catch (e) {
          throw new Error("Server returned HTTP " + res.status);
        }

        if (!res.ok) {
          throw new Error(data.detail || "Generation failed");
        }

        lastImageUrl = "data:image/png;base64," + data.image_base64;
        img.src = lastImageUrl;
        img.style.display = "block";
        placeholder.style.display = "none";
        dlBtn.style.display = "inline-block";
        status.style.color = "#34d399";
        status.innerText =
          "Status: " + data.status +
          " | Latency: " + data.latency_seconds + "s" +
          " | Size: " + data.size +
          " | Style: " + data.style +
          " | Engine: " + data.mode;
      } catch (err) {
        status.style.color = "#f87171";
        status.innerText = "Error: " + err.message;
        placeholder.innerText = "Generation failed.";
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
      a.click();
    }
  </script>
</body>
</html>
"""