from __future__ import annotations

import subprocess
import time
from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from app.main import app
from app.services.media import detect_video_platform, get_ffmpeg_exe


def _make_jpeg_bytes(color: tuple[int, int, int]) -> bytes:
    img = Image.new("RGB", (320, 480), color=color)
    buf = BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def _make_sample_mp4(tmp_path: Path, duration: int = 3) -> Path:
    ffmpeg = get_ffmpeg_exe()
    out = tmp_path / "sample_dance.mp4"
    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c=blue:s=320x480:d={duration}",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency=440:duration={duration}",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        str(out),
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    assert res.returncode == 0, f"Failed to create sample MP4: {res.stderr}"
    return out


def _poll_until_done(client: TestClient, job_id: str, timeout: float = 30.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = client.get(f"/api/jobs/{job_id}")
        assert r.status_code == 200
        data = r.json()
        if data["status"] in ("completed", "failed"):
            return data
        time.sleep(0.25)
    raise TimeoutError(f"Job {job_id} timed out")


def test_catalog_task_modes_and_homepage() -> None:
    client = TestClient(app)
    r_home = client.get("/")
    assert r_home.status_code == 200
    assert "DanceSwap AI Studio" in r_home.text
    assert "Link YouTube" in r_home.text

    r_cat = client.get("/api/catalog")
    assert r_cat.status_code == 200
    cat = r_cat.json()

    # 4 task modes with recommendations
    mode_ids = {m["id"] for m in cat["task_modes"]}
    assert mode_ids == {"full_swap", "face_only", "outfit_only", "character_only"}
    for mode in cat["task_modes"]:
        assert len(mode["recommendations"]) >= 3

    # 3 background modes
    assert {m["id"] for m in cat["background_modes"]} == {"image_bg", "video_bg", "green_screen"}

    # Face swap engines present
    motion_ids = {p["id"] for p in cat["motion_providers"]}
    assert {"insightface_local", "facefusion_local", "fal_pixverse_swap"}.issubset(motion_ids)

    # Platform detection for TikTok & YouTube
    assert detect_video_platform("https://www.tiktok.com/@user/video/123456") == "TikTok"
    assert detect_video_platform("https://www.youtube.com/shorts/abc123") == "YouTube"
    assert detect_video_platform("https://youtu.be/xyz789") == "YouTube"


def test_pipeline_without_garment_keeps_default_clothes(tmp_path: Path) -> None:
    video_path = _make_sample_mp4(tmp_path)
    person_bytes = _make_jpeg_bytes((210, 160, 140))

    with TestClient(app) as client:
        with video_path.open("rb") as vf:
            resp = client.post(
                "/api/jobs",
                files={
                    "person_image": ("person.jpg", person_bytes, "image/jpeg"),
                    "driving_video": ("dance.mp4", vf, "video/mp4"),
                },
                data={
                    "task_mode": "full_swap",
                    "vton_provider": "fal_fashn",
                    "motion_provider": "mock_motion",
                    "background_mode": "video_bg",
                    "keep_audio": "true",
                    "start_time": "0.5",
                    "max_duration": "5",
                },
            )
        assert resp.status_code == 200, resp.text
        job = resp.json()
        assert job["vton_provider"] == "skip"

        done = _poll_until_done(client, job["id"])
        assert done["status"] == "completed", done.get("error")
        assert done["tryon_image_url"] is None
        assert done["final_video_url"] is not None
        client.delete(f"/api/jobs/{job['id']}")


def test_outfit_only_auto_extracts_person_from_video(tmp_path: Path) -> None:
    video_path = _make_sample_mp4(tmp_path)
    garment_bytes = _make_jpeg_bytes((40, 90, 220))

    with TestClient(app) as client:
        with video_path.open("rb") as vf:
            resp = client.post(
                "/api/jobs",
                files={
                    "garment_image": ("shirt.jpg", garment_bytes, "image/jpeg"),
                    "driving_video": ("dance.mp4", vf, "video/mp4"),
                },
                data={
                    "task_mode": "outfit_only",
                    "vton_provider": "mock_vton",
                    "motion_provider": "mock_motion",
                    "background_mode": "video_bg",
                    "keep_audio": "true",
                    "max_duration": "5",
                },
            )
        assert resp.status_code == 200, resp.text
        job = resp.json()
        done = _poll_until_done(client, job["id"])
        assert done["status"] == "completed", done.get("error")
        # Auto-extracted person frame + try-on result + final video must all exist!
        assert done["person_image_url"] is not None
        assert done["tryon_image_url"] is not None
        assert done["final_video_url"] is not None
        client.delete(f"/api/jobs/{job['id']}")
