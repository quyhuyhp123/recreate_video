from __future__ import annotations

import asyncio
import os
from pathlib import Path

import httpx

from app.config import settings
from app.models import BackgroundMode, GarmentCategory, RuntimeCredentials
from app.providers.base import BaseMotionProvider, BaseVTONProvider, LogCallback


POLL_INTERVAL_SEC = 5.0
MAX_WAIT_SEC = 3 * 60 * 60  # Wan 2.2 Animate 14B trên Colab có thể render rất lâu


def _resolve_gpu_url(creds: RuntimeCredentials) -> str:
    url = (creds.selfhost_gpu_url or settings.selfhost_gpu_url or os.environ.get("SELFHOST_GPU_URL", "")).strip().rstrip("/")
    if not url:
        raise ValueError(
            "Thiếu SELFHOST_GPU_URL! Hãy mở notebook `colab/free_gpu_server.ipynb` trên Google Colab (hoặc RunPod/Local GPU), "
            "chạy server rồi dán link tunnel (https://....trycloudflare.com) vào mục Cài đặt."
        )
    return url


async def _submit_and_wait(
    client: httpx.AsyncClient,
    base_url: str,
    endpoint: str,
    files: dict,
    data: dict,
    output_path: Path,
    label: str,
    log: LogCallback,
) -> Path:
    """Gửi tác vụ tới GPU server và chờ kết quả.

    Giao thức mới (notebook hiện tại): POST trả JSON {"job_id"} ngay lập tức → poll
    GET /api/jobs/{id} → tải GET /api/jobs/{id}/result. Không giữ 1 request HTTP mở suốt
    quá trình render, nên tunnel (Cloudflare / ngrok) không cắt kết nối giữa chừng.

    Giao thức cũ (server trả thẳng file ảnh/video trong response POST) vẫn được hỗ trợ.
    """
    resp = await client.post(f"{base_url}{endpoint}", data=data, files=files)
    if resp.status_code >= 400:
        raise RuntimeError(f"GPU Server báo lỗi {label} ({resp.status_code}): {resp.text[:400]}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    content_type = resp.headers.get("content-type", "")
    if not content_type.startswith("application/json"):
        output_path.write_bytes(resp.content)  # server kiểu cũ trả thẳng file
        return output_path

    job_id = resp.json().get("job_id")
    if not job_id:
        raise RuntimeError(f"GPU Server không trả về job_id cho {label}: {resp.text[:300]}")
    log(f"GPU server đã nhận tác vụ {label} `{job_id}`. Đang chờ render...")

    waited = 0.0
    last_status = ""
    while waited < MAX_WAIT_SEC:
        await asyncio.sleep(POLL_INTERVAL_SEC)
        waited += POLL_INTERVAL_SEC
        poll = await client.get(f"{base_url}/api/jobs/{job_id}")
        if poll.status_code >= 400:
            raise RuntimeError(f"GPU Server báo lỗi khi kiểm tra tác vụ ({poll.status_code}): {poll.text[:300]}")
        info = poll.json()
        status = info.get("status", "")
        if status != last_status or int(waited) % 60 == 0:
            log(f"[GPU Server] {label}: {status} ({int(waited)}s){' — ' + info['message'] if info.get('message') else ''}")
            last_status = status
        if status == "done":
            async with client.stream("GET", f"{base_url}/api/jobs/{job_id}/result") as dl:
                dl.raise_for_status()
                with output_path.open("wb") as f:
                    async for chunk in dl.aiter_bytes(chunk_size=1024 * 256):
                        f.write(chunk)
            return output_path
        if status == "error":
            raise RuntimeError(f"GPU Server xử lý {label} thất bại: {info.get('error', 'không rõ lỗi')}")

    raise RuntimeError(f"Hết thời gian chờ GPU server xử lý {label} ({MAX_WAIT_SEC // 60} phút).")


class SelfHostVTONProvider(BaseVTONProvider):
    """Calls user's self-hosted / Google Colab GPU server (`POST /api/tryon`)."""

    async def run_tryon(
        self,
        person_image: Path,
        garment_image: Path,
        output_path: Path,
        category: GarmentCategory,
        creds: RuntimeCredentials,
        log: LogCallback,
    ) -> Path:
        base_url = _resolve_gpu_url(creds)
        log(f"Đang gửi ảnh thử đồ tới GPU server của bạn: {base_url}/api/tryon")
        async with httpx.AsyncClient(timeout=600.0, follow_redirects=True) as client:
            with person_image.open("rb") as pf, garment_image.open("rb") as gf:
                files = {
                    "person_image": (person_image.name, pf, "image/jpeg"),
                    "garment_image": (garment_image.name, gf, "image/jpeg"),
                }
                await _submit_and_wait(
                    client, base_url, "/api/tryon", files, {"category": category.value}, output_path, "VTON", log
                )
        log("Self-Host GPU VTON hoàn tất!")
        return output_path


class SelfHostMotionProvider(BaseMotionProvider):
    """Calls user's self-hosted / Google Colab GPU server (`POST /api/animate`) running Wan 2.2 Animate."""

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
        base_url = _resolve_gpu_url(creds)
        log(f"Đang gửi tác vụ Wan 2.2 Animate tới GPU server: {base_url}/api/animate (mode={background_mode.value})")
        async with httpx.AsyncClient(timeout=1800.0, follow_redirects=True) as client:
            with character_image.open("rb") as cf, driving_video.open("rb") as vf:
                files = {
                    "character_image": (character_image.name, cf, "image/jpeg"),
                    "driving_video": (driving_video.name, vf, "video/mp4"),
                }
                data = {
                    "background_mode": background_mode.value,
                    "resolution": resolution,
                    "prompt": prompt,
                }
                await _submit_and_wait(
                    client, base_url, "/api/animate", files, data, output_path, "Wan 2.2 Animate", log
                )
        log("Self-Host GPU Wan 2.2 Animate hoàn tất!")
        return output_path
