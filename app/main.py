Set-Content -Path app\main.py -Encoding utf8 -Value @"
import io
import os
import time
import uuid
import base64
from typing import Dict, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from PIL import Image, ImageDraw
from prometheus_client import Counter, Histogram, Gauge, generate_latest, CONTENT_TYPE_LATEST

app = FastAPI(title="SDXL Image Generation Pipeline", version="1.0.0")

# Runtime mode: 'mock' (CPU-safe demo/CI) or 'gpu' (requires CUDA + diffusers)
RUN_MODE = os.getenv("SDXL_MODE", "mock").lower()

# Prometheus Metrics
JOBS_TOTAL = Counter("sdxl_jobs_total", "Total image generation jobs", ["mode", "status"])
GEN_LATENCY = Histogram("sdxl_generation_seconds", "Time spent generating an image", ["mode"])
ACTIVE_MODE = Gauge("sdxl_active_mode_gpu", "1 if running in GPU mode, 0 if mock/CPU fallback")
ACTIVE_MODE.set(1.0 if RUN_MODE == "gpu" else 0.0)

# In-memory job store
jobs: Dict[str, dict] = {}


class GenerateRequest(BaseModel):
    prompt: str = Field(..., min_length=3, max_length=500, example="A futuristic server room in glowing blue neon")
    negative_prompt: Optional[str] = Field(default="blurry, low quality")
    width: int = Field(default=512, ge=256, le=1024)
    height: int = Field(default=512, ge=256, le=1024)
    steps: int = Field(default=20, ge=1, le=50)


def _generate_mock_image(prompt: str, width: int, height: int) -> str:
    """Creates a clean PNG placeholder image when running without a GPU."""
    img = Image.new("RGB", (width, height), color=(15, 23, 42))
    draw = ImageDraw.Draw(img)
    draw.rectangle([20, 20, width - 20, height - 20], outline=(56, 189, 248), width=3)
    draw.text((40, 40), "SDXL Pipeline (Mock Mode)", fill=(56, 189, 248))
    draw.text((40, 80), f"Prompt: {prompt[:45]}", fill=(241, 245, 249))
    draw.text((40, 120), f"Size: {width}x{height}", fill=(148, 163, 184))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("utf-8")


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
            "image_base64_preview": image_b64[:80] + "...",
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
"@