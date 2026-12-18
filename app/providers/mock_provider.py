from __future__ import annotations

import asyncio
from pathlib import Path

from app.models import BackgroundMode, GarmentCategory, RuntimeCredentials
from app.providers.base import BaseMotionProvider, BaseVTONProvider, LogCallback
from app.services.media import create_mock_dance_video, create_mock_tryon_preview


class MockVTONProvider(BaseVTONProvider):
    """Instant offline demo provider so users can verify the try-on pipeline without API keys."""

    async def run_tryon(
        self,
        person_image: Path,
        garment_image: Path,
        output_path: Path,
        category: GarmentCategory,
        creds: RuntimeCredentials,
        log: LogCallback,
    ) -> Path:
        log("[Demo Mode] Đang tạo ảnh thử đồ mẫu (local preview, không tốn phí)...")
        await asyncio.sleep(0.6)
        return await asyncio.to_thread(create_mock_tryon_preview, person_image, garment_image, output_path)


class MockMotionProvider(BaseMotionProvider):
    """Instant offline demo provider generating a real MP4 composition via ffmpeg."""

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
        log(f"[Demo Mode] Đang dựng video kiểm thử cục bộ bằng ffmpeg (chế độ nền: {background_mode.value})...")
        return await asyncio.to_thread(
            create_mock_dance_video,
            character_image,
            driving_video,
            output_path,
            background_mode.value,
        )
