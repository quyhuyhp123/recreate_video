from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any

import httpx

from app.config import settings
from app.models import BackgroundMode, GarmentCategory, RuntimeCredentials
from app.providers.base import BaseMotionProvider, BaseVTONProvider, LogCallback


def _resolve_fal_key(creds: RuntimeCredentials) -> str:
    key = (creds.fal_key or settings.fal_key or os.environ.get("FAL_KEY", "")).strip()
    if not key:
        raise ValueError(
            "Thiếu FAL_KEY! Hãy vào mục Cài đặt API Key trên giao diện (hoặc file .env) và nhập API Key từ https://fal.ai/dashboard/keys"
        )
    return key


async def _download_file(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    async with httpx.AsyncClient(follow_redirects=True, timeout=300.0) as client:
        async with client.stream("GET", url) as resp:
            resp.raise_for_status()
            with dest.open("wb") as f:
                async for chunk in resp.aiter_bytes(chunk_size=1024 * 64):
                    f.write(chunk)
    return dest


def _fal_upload_and_subscribe(
    api_key: str,
    endpoint: str,
    file_uploads: dict[str, Path],
    arguments: dict[str, Any],
    log: LogCallback,
) -> dict[str, Any]:
    import fal_client

    client = fal_client.SyncClient(key=api_key)
    payload = dict(arguments)
    for field_name, file_path in file_uploads.items():
        log(f"Đang tải file lên fal.ai ({file_path.name})...")
        uploaded_url = client.upload_file(str(file_path))
        payload[field_name] = uploaded_url

    log(f"Đang gửi tác vụ tới `{endpoint}`...")

    def on_queue_update(update: Any) -> None:
        if hasattr(update, "logs") and update.logs:
            for item in update.logs:
                msg = item.get("message") if isinstance(item, dict) else str(item)
                if msg:
                    log(f"[fal] {msg}")

    result = client.subscribe(
        endpoint,
        arguments=payload,
        with_logs=True,
        on_queue_update=on_queue_update,
    )
    return result


class FalFashnVTONProvider(BaseVTONProvider):
    ENDPOINT = "fal-ai/fashn/tryon/v1.5"

    async def run_tryon(
        self,
        person_image: Path,
        garment_image: Path,
        output_path: Path,
        category: GarmentCategory,
        creds: RuntimeCredentials,
        log: LogCallback,
    ) -> Path:
        api_key = _resolve_fal_key(creds)
        args = {
            "category": category.value,
            "garment_photo_type": "auto",
            "mode": "quality",
            # Mặc định fal trả PNG; ta lưu tryon_result.jpg và upload lại cho bước 2 → xin JPEG cho khớp định dạng
            "output_format": "jpeg",
        }
        result = await asyncio.to_thread(
            _fal_upload_and_subscribe,
            api_key,
            self.ENDPOINT,
            {"model_image": person_image, "garment_image": garment_image},
            args,
            log,
        )
        images = result.get("images") or []
        if not images:
            raise RuntimeError(f"FASHN v1.5 không trả về ảnh kết quả: {result}")
        image_url = images[0].get("url") if isinstance(images[0], dict) else str(images[0])
        log("FASHN v1.5 hoàn tất! Đang tải ảnh kết quả...")
        return await _download_file(image_url, output_path)


class FalKlingVTONProvider(BaseVTONProvider):
    ENDPOINT = "fal-ai/kling/v1-5/kolors-virtual-try-on"

    async def run_tryon(
        self,
        person_image: Path,
        garment_image: Path,
        output_path: Path,
        category: GarmentCategory,
        creds: RuntimeCredentials,
        log: LogCallback,
    ) -> Path:
        api_key = _resolve_fal_key(creds)
        result = await asyncio.to_thread(
            _fal_upload_and_subscribe,
            api_key,
            self.ENDPOINT,
            {"human_image_url": person_image, "garment_image_url": garment_image},
            {},
            log,
        )
        image_obj = result.get("image")
        image_url = image_obj.get("url") if isinstance(image_obj, dict) else None
        if not image_url and result.get("images"):
            first = result["images"][0]
            image_url = first.get("url") if isinstance(first, dict) else str(first)
        if not image_url:
            raise RuntimeError(f"Kling Kolors VTON không trả về ảnh kết quả: {result}")
        log("Kling Kolors VTON hoàn tất! Đang tải ảnh kết quả...")
        return await _download_file(image_url, output_path)


class FalKlingMotionProvider(BaseMotionProvider):
    ENDPOINTS = {
        "fal_kling_v26_std": "fal-ai/kling-video/v2.6/standard/motion-control",
        "fal_kling_v26_pro": "fal-ai/kling-video/v2.6/pro/motion-control",
        "fal_kling_v3_pro": "fal-ai/kling-video/v3/pro/motion-control",
    }

    def __init__(self, variant: str = "fal_kling_v26_std") -> None:
        self.variant = variant
        self.endpoint = self.ENDPOINTS.get(variant, self.ENDPOINTS["fal_kling_v26_std"])

    async def run_motion(
        self,
        character_image: Path,
        driving_video: Path,
        output_path: Path,
        background_mode: BackgroundMode,
        resolution: str,
        prompt: str,
        creds: RuntimeCredentials,
        log: LogCallback,
    ) -> Path:
        api_key = _resolve_fal_key(creds)

        # Map 3 UI background modes to Kling Motion Control parameters
        if background_mode == BackgroundMode.VIDEO_BG:
            orientation = "video"
            default_prompt = "Keep the original background, lighting and camera movement from the reference video. High quality realistic dance video."
        elif background_mode == BackgroundMode.GREEN_SCREEN:
            orientation = "video"
            default_prompt = "Solid bright chroma key green screen background (#00FF00), evenly lit studio lighting, clean edges around the dancer."
        else:
            orientation = "image"
            default_prompt = "Keep the original background and setting from the character image. Natural smooth dance motion, sharp face and outfit details."

        final_prompt = f"{default_prompt} {prompt}".strip() if prompt else default_prompt
        args: dict[str, Any] = {
            "character_orientation": orientation,
            "prompt": final_prompt,
        }

        log(f"Kling Motion Control ({self.variant}) — chế độ nền: {background_mode.value} (orientation={orientation})")
        result = await asyncio.to_thread(
            _fal_upload_and_subscribe,
            api_key,
            self.endpoint,
            {"image_url": character_image, "video_url": driving_video},
            args,
            log,
        )
        video_obj = result.get("video") or {}
        video_url = video_obj.get("url") if isinstance(video_obj, dict) else result.get("video_url")
        if not video_url:
            raise RuntimeError(f"Kling Motion Control không trả về video URL: {result}")
        log("Kling đã tạo video xong! Đang tải video về máy...")
        return await _download_file(video_url, output_path)


class FalWanAnimateProvider(BaseMotionProvider):
    ENDPOINT_MOVE = "fal-ai/wan/v2.2-14b/animate/move"
    ENDPOINT_REPLACE = "fal-ai/wan/v2.2-14b/animate/replace"

    async def run_motion(
        self,
        character_image: Path,
        driving_video: Path,
        output_path: Path,
        background_mode: BackgroundMode,
        resolution: str,
        prompt: str,
        creds: RuntimeCredentials,
        log: LogCallback,
    ) -> Path:
        api_key = _resolve_fal_key(creds)

        if background_mode == BackgroundMode.VIDEO_BG:
            endpoint = self.ENDPOINT_REPLACE
            mode_note = "Replace (thay người trực tiếp vào bối cảnh TikTok + Relighting)"
        else:
            endpoint = self.ENDPOINT_MOVE
            mode_note = "Move (giữ nền nhân vật / nền xanh)"

        # fal.ai Wan 2.2 Animate: resolution ∈ {480p, 580p, 720p}; KHÔNG có tham số prompt
        args: dict[str, Any] = {
            "resolution": "720p" if resolution in ("720p", "1080p") else "480p",
        }
        if prompt or background_mode == BackgroundMode.GREEN_SCREEN:
            log("Lưu ý: Wan 2.2 Animate (fal.ai) không nhận prompt / nền xanh — chạy theo ảnh nhân vật & video gốc.")

        log(f"Wan 2.2 Animate — chế độ {mode_note}, độ phân giải {args['resolution']}")
        result = await asyncio.to_thread(
            _fal_upload_and_subscribe,
            api_key,
            endpoint,
            {"image_url": character_image, "video_url": driving_video},
            args,
            log,
        )
        video_obj = result.get("video") or {}
        video_url = video_obj.get("url") if isinstance(video_obj, dict) else result.get("video_url")
        if not video_url:
            raise RuntimeError(f"Wan 2.2 Animate không trả về video URL: {result}")
        log("Wan 2.2 Animate hoàn tất! Đang tải video về máy...")
        return await _download_file(video_url, output_path)
