from __future__ import annotations

import asyncio
import os
from pathlib import Path

import httpx

from app.config import settings
from app.models import BackgroundMode, RuntimeCredentials
from app.providers.base import BaseMotionProvider, LogCallback


VIGGLE_BASE_URL = "https://apis.viggle.ai/v1"


def _resolve_viggle_key(creds: RuntimeCredentials) -> str:
    key = (creds.viggle_api_key or settings.viggle_api_key or os.environ.get("VIGGLE_API_KEY", "")).strip()
    if not key:
        raise ValueError(
            "Thiếu VIGGLE_API_KEY! Hãy nhập API Key của Viggle trong phần Cài đặt (lấy tại https://viggle.ai/developers)."
        )
    return key


class ViggleMotionProvider(BaseMotionProvider):
    """Viggle AI V1 REST API provider supporting both Mix (/v1/renders) and Remake (/v1/videos)."""

    def __init__(self, mode: str = "mix") -> None:
        self.mode = mode  # "mix" or "remake"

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
        api_key = _resolve_viggle_key(creds)
        headers = {"Authorization": f"Bearer {api_key}"}

        # Map our 3 background modes to Viggle background options
        bg_map = {
            BackgroundMode.IMAGE_BG: "white",
            BackgroundMode.VIDEO_BG: "original",
            BackgroundMode.GREEN_SCREEN: "green",
        }
        viggle_bg = bg_map.get(background_mode, "original")

        async with httpx.AsyncClient(follow_redirects=True, timeout=300.0) as client:
            if self.mode == "remake":
                endpoint = f"{VIGGLE_BASE_URL}/videos"
                poll_base = f"{VIGGLE_BASE_URL}/videos"
                log(f"Đang gửi tác vụ Viggle Remake (nền: {viggle_bg})...")
                with character_image.open("rb") as img_f, driving_video.open("rb") as vid_f:
                    files = {
                        "image": (character_image.name, img_f, "image/jpeg"),
                        "driving_video": (driving_video.name, vid_f, "video/mp4"),
                    }
                    data = {"enhance_mode": "planner", "bg_mode": viggle_bg}
                    resp = await client.post(endpoint, headers=headers, data=data, files=files)
            else:
                endpoint = f"{VIGGLE_BASE_URL}/renders"
                poll_base = f"{VIGGLE_BASE_URL}/renders"
                log(f"Đang gửi tác vụ Viggle Mix / Video Remix (nền: {viggle_bg})...")
                with character_image.open("rb") as img_f, driving_video.open("rb") as vid_f:
                    files = {
                        "image": (character_image.name, img_f, "image/jpeg"),
                        "motion_video": (driving_video.name, vid_f, "video/mp4"),
                    }
                    data = {"bg_mode": viggle_bg}
                    resp = await client.post(endpoint, headers=headers, data=data, files=files)

            if resp.status_code >= 400:
                raise RuntimeError(f"Viggle API báo lỗi ({resp.status_code}): {resp.text[:500]}")

            job_data = resp.json()
            task_id = job_data.get("id") or job_data.get("data", {}).get("id")
            if not task_id:
                raise RuntimeError(f"Không nhận được task ID từ Viggle API: {job_data}")

            log(f"Viggle đã tiếp nhận task `{task_id}`. Đang chờ render...")
            video_url = None
            for attempt in range(180):
                await asyncio.sleep(5)
                poll = await client.get(f"{poll_base}/{task_id}", headers=headers)
                poll.raise_for_status()
                pdata = poll.json()
                status = pdata.get("status") or pdata.get("data", {}).get("status")
                if attempt % 3 == 0:
                    log(f"[Viggle] Trạng thái: {status}")
                if status in ("ready", "completed", "succeeded"):
                    video_url = pdata.get("video_url") or pdata.get("data", {}).get("video_url")
                    break
                if status in ("failed", "cancelled", "error"):
                    raise RuntimeError(f"Viggle render thất bại: {pdata}")

            if not video_url:
                raise RuntimeError("Hết thời gian chờ hoặc Viggle không trả về video_url.")

            log("Viggle hoàn tất! Đang tải video kết quả...")
            async with client.stream("GET", video_url) as dl:
                dl.raise_for_status()
                output_path.parent.mkdir(parents=True, exist_ok=True)
                with output_path.open("wb") as out_f:
                    async for chunk in dl.aiter_bytes(chunk_size=1024 * 64):
                        out_f.write(chunk)

        return output_path
