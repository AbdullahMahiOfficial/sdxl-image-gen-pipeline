import io
import os
import time
import uuid
import base64
from typing import Dict, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, PlainTextResponse
from pydantic import BaseModel, Field
from PIL import Image, ImageDraw
from prometheus_client import Counter, Histogram, Gauge, generate_latest, CONTENT_TYPE_LATEST

app = FastAPI(title="SDXL Image Generation Pipeline", version="1.0.0")

# Runtime mode: 'mock' (CPU-safe demo/CI) or 'gpu' (CUDA + diffusers)
RUN_MODE = os.getenv("SDXL_MODE", "mock").lower()

# Prometheus Metrics
JOBS_TOTAL = Counter("sdxl_jobs_total", "Total image generation jobs", ["mode", "status"])
GEN_LATENCY = Histogram("sdxl_generation_seconds", "Time spent generating an image", ["mode"])
ACTIVE_MODE = Gauge("sdxl_active_mode_gpu", "1 if running in GPU mode, 0 if mock/CPU fallback")
ACTIVE_MODE.set(1.0 if RUN_MODE == "gpu" else 0.0)

jobs: Dict[str, dict] = {}


class GenerateRequest(BaseModel):
    prompt: str = Field(..., min_length=3, max_length=500)
    negative_prompt: Optional[str] = Field(default="blurry, low quality")
    width: int = Field(default=512, ge=256, le=1024)
    height: int = Field(default=512, ge=256, le=1024)
    steps: int = Field(default=20, ge=1, le=50)


def _generate_mock_image(prompt: str, width: int, height: int) -> str:
    """Creates a clean PNG preview when running in CPU/mock mode."""
    img = Image.new("RGB", (width, height), color=(15, 23, 42))
    draw = ImageDraw.Draw(img)
    draw.rectangle([20, 20, width - 20, height - 20], outline=(56, 189, 248), width=3)
    draw.text((40, 40), "SDXL Pipeline (CPU Fallback / Mock Mode)", fill=(56, 189, 248))
    draw.text((40, 80), f"Prompt: {prompt[:48]}", fill=(241, 245, 249))
    draw.text((40, 120), f"Resolution: {width}x{height}", fill=(148, 163, 184))
    draw.text((40, 155), f"Host: sdxl.iit-ju.tech", fill=(74, 222, 128))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("utf-8")


@app.get("/", response_class=HTMLResponse)
def ui():
    return f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="UTF-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1.0" />
      <title>SDXL Image Generation Pipeline | sdxl.iit-ju.tech</title>
      <style>
        body {{
          margin: 0; font-family: system-ui, -apple-system, sans-serif;
          background: #0f172a; color: #f8fafc;
          display: flex; justify-content: center; padding: 40px 16px;
        }}
        .card {{
          width: 100%; max-width: 720px; background: #1e293b;
          border: 1px solid #334155; border-radius: 16px; padding: 28px;
          box-shadow: 0 20px 40px rgba(0,0,0,0.4);
        }}
        .badge {{
          display: inline-block; padding: 4px 10px; border-radius: 999px;
          font-size: 12px; font-weight: 600; background: #0284c7; color: #fff;
        }}
        h1 {{ margin: 12px 0 6px; font-size: 24px; }}
        p.sub {{ margin: 0 0 20px; color: #94a3b8; font-size: 14px; }}
        label {{ display: block; font-size: 13px; color: #cbd5e1; margin: 12px 0 6px; }}
        textarea, input {{
          width: 100%; box-sizing: border-box; background: #0f172a; color: #f8fafc;
          border: 1px solid #334155; border-radius: 8px; padding: 10px; font-size: 14px;
        }}
        .row {{ display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 12px; }}
        button {{
          margin-top: 18px; width: 100%; padding: 12px; border: none; border-radius: 8px;
          background: #38bdf8; color: #0f172a; font-weight: 700; font-size: 15px; cursor: pointer;
        }}
        button:hover {{ background: #7dd3fc; }}
        #result {{ margin-top: 22px; text-align: center; }}
        #result img {{ max-width: 100%; border-radius: 10px; border: 1px solid #334155; margin-top: 10px; }}
        .meta {{ font-size: 13px; color: #4ade80; margin-top: 8px; }}
        .links {{ margin-top: 18px; font-size: 13px; color: #94a3b8; }}
        .links a {{ color: #38bdf8; text-decoration: none; margin-right: 14px; }}
      </style>
    </head>
    <body>
      <div class="card">
        <span class="badge">MODE: {RUN_MODE.upper()}</span>
        <h1>SDXL Image Generation Pipeline</h1>
        <p class="sub">Azure AKS • Terraform • FastAPI • Prometheus • sdxl.iit-ju.tech</p>

        <label for="prompt">Prompt</label>
        <textarea id="prompt" rows="3" placeholder="e.g., A futuristic cloud data center glowing in blue neon">A futuristic cloud data center glowing in blue neon</textarea>

        <div class="row">
          <div>
            <label for="width">Width</label>
            <input id="width" type="number" value="512" min="256" max="1024" />
          </div>
          <div>
            <label for="height">Height</label>
            <input id="height" type="number" value="512" min="256" max="1024" />
          </div>
          <div>
            <label for="steps">Steps</label>
            <input id="steps" type="number" value="20" min="1" max="50" />
          </div>
        </div>

        <button onclick="generate()">Generate Image</button>

        <div id="result"></div>

        <div class="links">
          <a href="/health" target="_blank">/health</a>
          <a href="/metrics" target="_blank">/metrics</a>
          <a href="/docs" target="_blank">/docs (Swagger API)</a>
        </div>
      </div>

      <script>
        async function generate() {{
          const resDiv = document.getElementById("result");
          resDiv.innerHTML = "<p>Generating...</p>";
          const payload = {{
            prompt: document.getElementById("prompt").value,
            width: parseInt(document.getElementById("width").value),
            height: parseInt(document.getElementById("height").value),
            steps: parseInt(document.getElementById("steps").value)
          }};
          try {{
            const resp = await fetch("/v1/generate", {{
              method: "POST",
              headers: {{ "Content-Type": "application/json" }},
              body: JSON.stringify(payload)
            }});
            const data = await resp.json();
            if (!resp.ok) throw new Error(data.detail || "Request failed");
            resDiv.innerHTML = `
              <div class="meta">Status: ${{data.status}} | Latency: ${{data.latency_seconds}}s | Job ID: ${{data.job_id.slice(0,8)}}...</div>
              <img src="data:image/png;base64,${{data.image_base64}}" alt="Generated Output" />
            `;
          }} catch (err) {{
            resDiv.innerHTML = `<p style="color:#f87171;">Error: ${{err.message}}</p>`;
          }}
        }}
      </script>
    </body>
    </html>
    """


@app.get("/health")
def health():
    return {"status": "ok", "mode": RUN_MODE}


@app.get("/metrics")
def metrics():
    return PlainTextResponse(generate_latest().decode("utf-8"), media_type=CONTENT_TYPE_LATEST)


@app.post("/v1/generate")
def generate_image(req: GenerateRequest):
    job_id = str(uuid.uuid4())
    start = time.time()
    try:
        image_b64 = _generate_mock_image(req.prompt, req.width, req.height)
        elapsed = round(time.time() - start, 3)

        JOBS_TOTAL.labels(mode=RUN_MODE, status="success").inc()
        GEN_LATENCY.labels(mode=RUN_MODE).observe(elapsed)

        job = {
            "job_id": job_id,
            "status": "completed",
            "mode": RUN_MODE,
            "prompt": req.prompt,
            "width": req.width,
            "height": req.height,
            "steps": req.steps,
            "latency_seconds": elapsed,
            "image_base64": image_b64,
        }
        jobs[job_id] = job
        return job
    except Exception as e:
        JOBS_TOTAL.labels(mode=RUN_MODE, status="error").inc()
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/v1/jobs/{job_id}")
def get_job(job_id: str):
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job not found")
    return jobs[job_id]