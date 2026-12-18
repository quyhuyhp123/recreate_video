from __future__ import annotations

from enum import Enum
from typing import Any, Optional
from pydantic import BaseModel, Field


class JobStatus(str, Enum):
    QUEUED = "queued"
    DOWNLOADING = "downloading"
    TRYON = "tryon"
    ANIMATING = "animating"
    POSTPROCESSING = "postprocessing"
    COMPLETED = "completed"
    FAILED = "failed"


class TaskMode(str, Enum):
    FULL_SWAP = "full_swap"
    FACE_ONLY = "face_only"
    OUTFIT_ONLY = "outfit_only"
    CHARACTER_ONLY = "character_only"


class BackgroundMode(str, Enum):
    IMAGE_BG = "image_bg"
    VIDEO_BG = "video_bg"
    GREEN_SCREEN = "green_screen"


class GarmentCategory(str, Enum):
    AUTO = "auto"
    TOPS = "tops"
    BOTTOMS = "bottoms"
    ONE_PIECES = "one-pieces"


class RuntimeCredentials(BaseModel):
    fal_key: str = ""
    viggle_api_key: str = ""
    hf_token: str = ""
    selfhost_gpu_url: str = ""
    facefusion_dir: str = ""
    enable_face_enhance: bool = True
    hf_vton_space: str = ""  # Space tùy chỉnh cho CatVTON / Leffa
    hf_idm_vton_space: str = ""  # Space tùy chỉnh cho IDM-VTON (tách riêng để 2 engine không ghi đè nhau)
    hf_motion_space: str = ""


class JobRecord(BaseModel):
    id: str
    status: JobStatus = JobStatus.QUEUED
    progress: int = 0
    step_message: str = "Đang khởi tạo..."
    created_at: str
    updated_at: str

    # Configuration
    task_mode: TaskMode = TaskMode.FULL_SWAP
    vton_provider: str = "skip"
    motion_provider: str = "fal_kling_v26_std"
    background_mode: BackgroundMode = BackgroundMode.IMAGE_BG
    garment_category: GarmentCategory = GarmentCategory.AUTO
    resolution: str = "720p"
    keep_audio: bool = True
    start_time: float = 0.0
    max_duration: int = 15
    prompt: str = ""
    video_source_url: str = ""
    video_source_type: str = "upload"  # upload | tiktok | youtube
    # Bước 3: tăng độ nét video cuối
    enhance_provider: str = "none"
    enhance_resolution: str = "1080p"

    # Artifacts (relative URLs served under /files/...)
    person_image_url: Optional[str] = None
    garment_image_url: Optional[str] = None
    driving_video_url: Optional[str] = None
    tryon_image_url: Optional[str] = None
    raw_video_url: Optional[str] = None
    final_video_url: Optional[str] = None

    # Metadata & logs
    video_duration_sec: Optional[float] = None
    estimated_cost_usd: float = 0.0
    error: Optional[str] = None
    logs: list[str] = Field(default_factory=list)
    extra: dict[str, Any] = Field(default_factory=dict)
