from __future__ import annotations

import importlib.util
import os
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

try:
    import truststore

    truststore.inject_into_ssl()
except Exception:
    pass

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import (
    BACKGROUND_MODES,
    ENHANCE_PROVIDERS,
    ENHANCE_RESOLUTIONS,
    MOTION_PROVIDERS,
    OUTPUTS_DIR,
    STATIC_DIR,
    TASK_MODES,
    VTON_PROVIDERS,
    settings,
)
from app.services.pipeline import MIN_BILLABLE_SECONDS
from app.models import BackgroundMode, GarmentCategory, JobRecord, RuntimeCredentials, TaskMode
from app.services.job_manager import job_manager
from app.services.rules import JobConfigError, resolve_job_config


app = FastAPI(
    title="DanceSwap AI Studio",
    description="Thay nhân vật, thay mặt (InsightFace / FaceFusion) & thay quần áo theo video TikTok / YouTube.",
    version="1.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


async def _save_upload(upload: UploadFile, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("wb") as f:
        shutil.copyfileobj(upload.file, f)
    await upload.close()
    return dest


@app.get("/api/health")
async def health() -> dict:
    return {
        "status": "ok",
        "app": "DanceSwap AI Studio",
        "insightface_installed": importlib.util.find_spec("insightface") is not None,
        "facefusion_cli": shutil.which("facefusion") is not None,
    }


@app.get("/api/catalog")
async def get_catalog() -> dict:
    """Return task modes, recommendations, providers, background modes, and env config status."""
    return {
        "task_modes": TASK_MODES,
        "vton_providers": VTON_PROVIDERS,
        "motion_providers": MOTION_PROVIDERS,
        "background_modes": BACKGROUND_MODES,
        "enhance_providers": ENHANCE_PROVIDERS,
        "enhance_resolutions": ENHANCE_RESOLUTIONS,
        "env_configured": {
            "fal_key": bool(settings.fal_key or os.environ.get("FAL_KEY")),
            "viggle_api_key": bool(settings.viggle_api_key or os.environ.get("VIGGLE_API_KEY")),
            "hf_token": bool(settings.hf_token or os.environ.get("HF_TOKEN")),
            "selfhost_gpu_url": bool(settings.selfhost_gpu_url or os.environ.get("SELFHOST_GPU_URL")),
            "facefusion_dir": bool(
                settings.facefusion_dir or os.environ.get("FACEFUSION_DIR") or shutil.which("facefusion")
            ),
        },
        "local_capabilities": {
            "insightface_ready": (
                importlib.util.find_spec("insightface") is not None
                and importlib.util.find_spec("onnxruntime") is not None
                and importlib.util.find_spec("cv2") is not None
            ),
            "facefusion_cli_ready": bool(
                settings.facefusion_dir or os.environ.get("FACEFUSION_DIR") or shutil.which("facefusion")
            ),
        },
        "max_video_seconds": settings.max_video_seconds,
        "min_billable_seconds": MIN_BILLABLE_SECONDS,
    }


@app.post("/api/jobs", response_model=JobRecord)
async def create_job(
    person_image: Optional[UploadFile] = File(None, description="Ảnh nhân vật / khuôn mặt (tùy chọn ở chế độ chỉ thay quần áo)"),
    garment_image: Optional[UploadFile] = File(None, description="Ảnh quần áo (tùy chọn)"),
    driving_video: Optional[UploadFile] = File(None, description="Video nhảy .mp4 (hoặc dán link TikTok / YouTube)"),
    video_source_url: str = Form(""),
    video_source_type: str = Form("upload"),  # upload | tiktok | youtube
    tiktok_url: str = Form(""),  # backward-compatible alias
    task_mode: TaskMode = Form(TaskMode.FULL_SWAP),
    # Bỏ trống → dùng mặc định của chế độ đã chọn (default_vton / default_motion / default_bg trong config)
    vton_provider: str = Form(""),
    motion_provider: str = Form(""),
    background_mode: Optional[BackgroundMode] = Form(None),
    garment_category: GarmentCategory = Form(GarmentCategory.AUTO),
    resolution: str = Form("720p"),
    keep_audio: bool = Form(True),
    start_time: float = Form(0.0),
    max_duration: int = Form(10),
    prompt: str = Form(""),
    # Bước 3: tăng độ nét video cuối (mặc định làm nét miễn phí bằng ffmpeg lên 1080p)
    enhance_provider: str = Form("ffmpeg_sharpen"),
    enhance_resolution: str = Form("1080p"),
    # Optional runtime API keys & local paths from UI settings drawer
    fal_key: str = Form(""),
    viggle_api_key: str = Form(""),
    hf_token: str = Form(""),
    selfhost_gpu_url: str = Form(""),
    facefusion_dir: str = Form(""),
    enable_face_enhance: bool = Form(True),
    hf_vton_space: str = Form(""),
    hf_idm_vton_space: str = Form(""),
    hf_motion_space: str = Form(""),
) -> JobRecord:
    has_video_file = driving_video is not None and bool(driving_video.filename)
    clean_url = (video_source_url or tiktok_url).strip()
    if not has_video_file and not clean_url:
        raise HTTPException(status_code=400, detail="Vui lòng tải lên video nhảy (.mp4) hoặc dán link TikTok / YouTube.")

    has_person = person_image is not None and bool(person_image.filename)
    has_garment = garment_image is not None and bool(garment_image.filename)

    mode_cfg = next(m for m in TASK_MODES if m["id"] == task_mode.value)
    # Chế độ không dùng quần áo (face_only / character_only) → bỏ qua ảnh quần áo nếu lỡ gửi lên
    if mode_cfg.get("needs_garment") == "none":
        has_garment = False

    # Kiểm tra tổ hợp Chế độ × VTON × Engine × Nền TRƯỚC khi lưu file / tải video / tốn phí API
    try:
        resolved = resolve_job_config(
            task_mode=task_mode.value,
            vton_provider=vton_provider,
            motion_provider=motion_provider,
            background_mode=(background_mode.value if background_mode else mode_cfg.get("default_bg", "video_bg")),
            garment_category=garment_category.value,
            max_duration=max_duration,
            has_person=has_person,
            has_garment=has_garment,
            prompt=prompt,
            enhance_provider=enhance_provider,
            enhance_resolution=enhance_resolution,
        )
    except JobConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    job_id = uuid.uuid4().hex[:10]
    job_dir = OUTPUTS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    person_raw: Optional[Path] = None
    if has_person and person_image is not None:
        person_ext = Path(person_image.filename or "person.jpg").suffix or ".jpg"
        person_raw = await _save_upload(person_image, job_dir / f"person_raw{person_ext}")

    garment_raw: Optional[Path] = None
    if has_garment and garment_image is not None:
        g_ext = Path(garment_image.filename or "garment.jpg").suffix or ".jpg"
        garment_raw = await _save_upload(garment_image, job_dir / f"garment_raw{g_ext}")

    video_raw: Optional[Path] = None
    if has_video_file and driving_video is not None:
        v_ext = Path(driving_video.filename or "dance.mp4").suffix or ".mp4"
        video_raw = await _save_upload(driving_video, job_dir / f"driving_raw{v_ext}")

    now = datetime.now(timezone.utc).isoformat()
    job = JobRecord(
        id=job_id,
        created_at=now,
        updated_at=now,
        task_mode=task_mode,
        vton_provider=resolved.vton_provider,
        motion_provider=resolved.motion_provider,
        background_mode=BackgroundMode(resolved.background_mode),
        garment_category=garment_category,
        resolution=resolution,
        keep_audio=keep_audio,
        start_time=max(0.0, float(start_time)),
        max_duration=resolved.max_duration,
        enhance_provider=resolved.enhance_provider,
        enhance_resolution=resolved.enhance_resolution,
        prompt=prompt.strip(),
        video_source_url=clean_url,
        video_source_type=video_source_type,
        logs=[f"Đã tạo tác vụ ({task_mode.value}). Đang đưa vào hàng đợi xử lý..."],
        extra={"warnings": resolved.warnings} if resolved.warnings else {},
    )

    creds = RuntimeCredentials(
        fal_key=fal_key,
        viggle_api_key=viggle_api_key,
        hf_token=hf_token,
        selfhost_gpu_url=selfhost_gpu_url,
        facefusion_dir=facefusion_dir,
        enable_face_enhance=enable_face_enhance,
        hf_vton_space=hf_vton_space,
        hf_idm_vton_space=hf_idm_vton_space,
        hf_motion_space=hf_motion_space,
    )

    return job_manager.create_and_start(
        job=job,
        job_dir=job_dir,
        person_raw_path=person_raw,
        garment_raw_path=garment_raw,
        driving_video_raw_path=video_raw,
        creds=creds,
    )


@app.get("/api/jobs", response_model=list[JobRecord])
async def list_jobs() -> list[JobRecord]:
    return job_manager.list_jobs()


@app.get("/api/jobs/{job_id}", response_model=JobRecord)
async def get_job(job_id: str) -> JobRecord:
    job = job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Không tìm thấy tác vụ.")
    return job


@app.delete("/api/jobs/{job_id}")
async def delete_job(job_id: str) -> dict:
    ok = job_manager.delete_job(job_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Không tìm thấy tác vụ.")
    return {"deleted": True, "id": job_id}


# Chỉ phục vụ thư mục outputs (ảnh/video kết quả) — không lộ jobs.json hay data/models
app.mount("/files/outputs", StaticFiles(directory=str(OUTPUTS_DIR)), name="files")
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def index() -> FileResponse:
    index_file = STATIC_DIR / "index.html"
    if not index_file.exists():
        raise HTTPException(status_code=404, detail="Chưa có giao diện static/index.html")
    return FileResponse(str(index_file))
