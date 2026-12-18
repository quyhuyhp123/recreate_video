"""Bước 3 (tùy chọn): tăng độ nét / nâng độ phân giải video cuối."""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from app.models import RuntimeCredentials
from app.providers.base import LogCallback
from app.providers.fal_provider import _download_file, _fal_upload_and_subscribe, _resolve_fal_key
from app.services.media import enhance_video_ffmpeg, probe_video_stream


# fal-ai/bytedance-upscaler: target_resolution ∈ {1080p, 2k, 4k, 6k, 8k}
BYTEDANCE_RESOLUTION = {"720p": "1080p", "1080p": "1080p", "1440p": "2k", "2160p": "4k"}


async def _run_fal_upscaler(
    endpoint: str,
    arguments: dict[str, Any],
    input_video: Path,
    output_video: Path,
    creds: RuntimeCredentials,
    log: LogCallback,
) -> Path:
    api_key = _resolve_fal_key(creds)
    result = await asyncio.to_thread(
        _fal_upload_and_subscribe, api_key, endpoint, {"video_url": input_video}, arguments, log
    )
    video_obj = result.get("video") or {}
    video_url = video_obj.get("url") if isinstance(video_obj, dict) else None
    if not video_url:
        raise RuntimeError(f"{endpoint} không trả về video URL: {result}")
    log("Đã tăng nét xong trên fal.ai! Đang tải video về máy...")
    return await _download_file(video_url, output_video)


async def run_enhancement(
    provider_id: str,
    input_video: Path,
    output_video: Path,
    target_resolution: str,
    creds: RuntimeCredentials,
    log: LogCallback,
) -> Path:
    """Tăng độ nét `input_video` → `output_video`. Trả về đường dẫn video đã tăng nét."""
    if provider_id == "ffmpeg_sharpen":
        log(f"Tăng độ nét — Đang làm nét + nâng lên {target_resolution} bằng ffmpeg (miễn phí, chạy trên máy)...")
        return await asyncio.to_thread(enhance_video_ffmpeg, input_video, output_video, target_resolution, log)

    if provider_id == "fal_seedvr":
        log(f"Tăng độ nét — Đang upscale bằng SeedVR2 (fal.ai) lên {target_resolution}...")
        args = {
            "upscale_mode": "target",
            "target_resolution": target_resolution,  # ∈ {720p, 1080p, 1440p, 2160p}
            "output_format": "X264 (.mp4)",
            "output_quality": "high",
        }
        return await _run_fal_upscaler("fal-ai/seedvr/upscale/video", args, input_video, output_video, creds, log)

    if provider_id == "fal_bytedance_upscaler":
        target = BYTEDANCE_RESOLUTION.get(target_resolution, "1080p")
        _, _, fps = probe_video_stream(input_video)
        log(f"Tăng độ nét — Đang tăng nét bằng ByteDance Upscaler (preset aigc) lên {target}...")
        args: dict[str, Any] = {
            "target_resolution": target,
            "enhancement_preset": "aigc",  # preset dành cho nội dung do AI tạo
            "enhancement_tier": "standard",
            "fidelity": "high",
        }
        if 1 <= fps <= 120:
            args["target_fps"] = round(fps, 3)  # giữ nguyên fps để nhạc gốc khớp nhịp
        return await _run_fal_upscaler(
            "fal-ai/bytedance-upscaler/upscale/video", args, input_video, output_video, creds, log
        )

    if provider_id == "fal_realesrgan":
        log("Tăng độ nét — Đang upscale x2 bằng RealESRGAN (fal.ai)...")
        return await _run_fal_upscaler("fal-ai/video-upscaler", {"scale": 2}, input_video, output_video, creds, log)

    raise ValueError(f"Mô hình tăng nét không hợp lệ: {provider_id}")
