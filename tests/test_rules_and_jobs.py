from __future__ import annotations

import json
import subprocess
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.config import DATA_DIR, JOBS_FILE, OUTPUTS_DIR
from app.main import app
from app.models import JobRecord, JobStatus
from app.services.job_manager import JobManager
from app.services.media import get_ffmpeg_exe, probe_video_codecs, strip_audio, trim_video_if_needed
from app.services.pipeline import JobCancelled
from app.services.rules import JobConfigError, resolve_job_config


def _jpeg() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (320, 480), (200, 150, 120)).save(buf, format="JPEG")
    return buf.getvalue()


def _mp4(tmp_path: Path, name: str = "clip.mp4", duration: int = 3, extra: list[str] | None = None) -> Path:
    out = tmp_path / name
    cmd = [
        get_ffmpeg_exe(), "-y",
        "-f", "lavfi", "-i", f"color=c=red:s=320x480:d={duration}",
        "-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}",
        *(extra or ["-c:v", "libx264", "-pix_fmt", "yuv420p"]),
        "-c:a", "aac", "-shortest", str(out),
    ]
    assert subprocess.run(cmd, capture_output=True).returncode == 0
    return out


def _resolve(**overrides):
    params = dict(
        task_mode="full_swap", vton_provider="", motion_provider="", background_mode="image_bg",
        garment_category="auto", max_duration=10, has_person=True, has_garment=False,
    )
    params.update(overrides)
    return resolve_job_config(**params)


# ---------------------------------------------------------------- data dir isolation
def test_tests_use_temporary_data_dir() -> None:
    assert "danceswap_test_data_" in str(DATA_DIR)


# ---------------------------------------------------------------- rules
def test_face_swap_engine_rejected_outside_face_only() -> None:
    with pytest.raises(JobConfigError, match="chỉ thay khuôn mặt"):
        _resolve(motion_provider="insightface_local", has_garment=True, vton_provider="fal_fashn")


def test_full_motion_engine_rejected_in_face_only() -> None:
    with pytest.raises(JobConfigError):
        _resolve(task_mode="face_only", motion_provider="fal_kling_v26_pro")


def test_mock_engine_allowed_in_every_mode() -> None:
    for mode in ("full_swap", "face_only", "outfit_only", "character_only"):
        res = _resolve(task_mode=mode, motion_provider="mock_motion", has_garment=True, vton_provider="mock_vton",
                       background_mode="video_bg")
        assert res.motion_provider == "mock_motion"


def test_garment_with_skip_vton_is_rejected() -> None:
    with pytest.raises(JobConfigError, match="Giữ quần áo mặc định"):
        _resolve(has_garment=True, vton_provider="skip")
    with pytest.raises(JobConfigError):
        _resolve(task_mode="outfit_only", has_person=False, has_garment=True, vton_provider="skip")


def test_unknown_provider_ids_rejected() -> None:
    with pytest.raises(JobConfigError):
        _resolve(motion_provider="does_not_exist")
    with pytest.raises(JobConfigError):
        _resolve(has_garment=True, vton_provider="does_not_exist")


def test_empty_choices_fall_back_to_mode_defaults() -> None:
    res = _resolve(task_mode="outfit_only", has_person=False, has_garment=True, background_mode="video_bg")
    assert (res.vton_provider, res.motion_provider) == ("fal_fashn", "fal_wan22_animate")


def test_face_only_forces_video_background_and_skips_garment() -> None:
    res = _resolve(task_mode="face_only", background_mode="green_screen", has_garment=True)
    assert res.background_mode == "video_bg"
    assert res.vton_provider == "skip"


def test_kling_limits_and_background_warning() -> None:
    res = _resolve(motion_provider="fal_kling_v26_pro", background_mode="image_bg", max_duration=25)
    # character_orientation=image → tối đa 10s/lần, nhưng video KHÔNG bị cắt: sẽ tự chia đoạn
    assert res.max_duration == 25
    assert any("tự chia" in w and "10s" in w for w in res.warnings)
    res = _resolve(motion_provider="fal_kling_v26_pro", background_mode="video_bg", max_duration=25)
    assert res.max_duration == 25
    assert any("không giữ nền video gốc" in w for w in res.warnings)


def test_idm_vton_category_warning() -> None:
    res = _resolve(has_garment=True, vton_provider="hf_idm_vton", garment_category="bottoms",
                   motion_provider="hf_wan_animate", background_mode="video_bg")
    assert any("IDM-VTON" in w for w in res.warnings)


def test_api_rejects_invalid_combo_before_saving_files(tmp_path: Path) -> None:
    before = set(OUTPUTS_DIR.iterdir())
    video = _mp4(tmp_path)
    with TestClient(app) as client, video.open("rb") as vf:
        resp = client.post(
            "/api/jobs",
            files={
                "person_image": ("p.jpg", _jpeg(), "image/jpeg"),
                "garment_image": ("g.jpg", _jpeg(), "image/jpeg"),
                "driving_video": ("d.mp4", vf, "video/mp4"),
            },
            data={"task_mode": "full_swap", "vton_provider": "fal_fashn", "motion_provider": "insightface_local"},
        )
    assert resp.status_code == 400
    assert set(OUTPUTS_DIR.iterdir()) == before


def test_internal_files_not_served() -> None:
    JOBS_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not JOBS_FILE.exists():
        JOBS_FILE.write_text("[]", encoding="utf-8")
    with TestClient(app) as client:
        assert client.get("/files/jobs.json").status_code == 404
        assert client.get("/files/outputs/jobs.json").status_code == 404


# ---------------------------------------------------------------- job manager
def _record(job_id: str, status: JobStatus) -> dict:
    return JobRecord(id=job_id, status=status, created_at="2026-01-01T00:00:00", updated_at="x").model_dump(mode="json")


def test_running_jobs_marked_failed_after_restart() -> None:
    JOBS_FILE.write_text(json.dumps([_record("r1", JobStatus.ANIMATING), _record("c1", JobStatus.COMPLETED)]),
                         encoding="utf-8")
    mgr = JobManager()
    assert mgr.get_job("r1").status == JobStatus.FAILED
    assert "khởi động lại" in (mgr.get_job("r1").error or "")
    assert mgr.get_job("c1").status == JobStatus.COMPLETED
    saved = {j["id"]: j["status"] for j in json.loads(JOBS_FILE.read_text(encoding="utf-8"))}
    assert saved["r1"] == "failed"


def test_corrupt_jobs_file_is_backed_up_not_lost() -> None:
    JOBS_FILE.write_text("{not json", encoding="utf-8")
    JobManager()
    backups = list(JOBS_FILE.parent.glob("jobs.corrupt-*.json"))
    assert backups and backups[-1].read_text(encoding="utf-8") == "{not json"
    for b in backups:
        b.unlink()


def test_deleted_job_is_not_resurrected_by_late_updates() -> None:
    JOBS_FILE.write_text(json.dumps([_record("d1", JobStatus.ANIMATING)]), encoding="utf-8")
    mgr = JobManager()
    job = mgr.get_job("d1")
    assert mgr.delete_job("d1")
    with pytest.raises(JobCancelled):
        mgr.update_job(job)  # worker thread vẫn còn log sau khi job bị xóa
    assert mgr.get_job("d1") is None
    assert all(j["id"] != "d1" for j in json.loads(JOBS_FILE.read_text(encoding="utf-8")))


# ---------------------------------------------------------------- media
def test_strip_audio_removes_track(tmp_path: Path) -> None:
    src = _mp4(tmp_path)
    assert probe_video_codecs(src)[1] is True
    out = strip_audio(src, tmp_path / "silent.mp4")
    assert probe_video_codecs(out)[1] is False


def test_non_h264_or_non_mp4_input_is_normalized(tmp_path: Path) -> None:
    src = _mp4(tmp_path, name="clip.mov")
    out, duration = trim_video_if_needed(src, tmp_path / "prepared.mp4", max_duration=10)
    assert out.suffix == ".mp4" and out.name == "prepared.mp4"
    assert probe_video_codecs(out) == ("h264", True)
    assert duration > 0


def test_start_time_beyond_video_is_clear_error(tmp_path: Path) -> None:
    src = _mp4(tmp_path, duration=3)
    with pytest.raises(ValueError, match="vượt quá độ dài video"):
        trim_video_if_needed(src, tmp_path / "x.mp4", max_duration=10, start_time=8)


def test_keep_audio_false_produces_silent_final_video(tmp_path: Path) -> None:
    video = _mp4(tmp_path)
    with TestClient(app) as client, video.open("rb") as vf:
        resp = client.post(
            "/api/jobs",
            files={"person_image": ("p.jpg", _jpeg(), "image/jpeg"), "driving_video": ("d.mp4", vf, "video/mp4")},
            data={"task_mode": "character_only", "motion_provider": "mock_motion", "background_mode": "image_bg",
                  "keep_audio": "false", "max_duration": "5"},
        )
        assert resp.status_code == 200, resp.text
        job_id = resp.json()["id"]
        import time
        for _ in range(120):
            data = client.get(f"/api/jobs/{job_id}").json()
            if data["status"] in ("completed", "failed"):
                break
            time.sleep(0.25)
        assert data["status"] == "completed", data.get("error")
        assert data["final_video_url"].startswith("/files/outputs/")
        assert client.get(data["final_video_url"]).status_code == 200
        final_path = OUTPUTS_DIR / data["final_video_url"].removeprefix("/files/outputs/")
        assert probe_video_codecs(final_path)[1] is False
        client.delete(f"/api/jobs/{job_id}")


# ---------------------------------------------------------------- self-host (Colab) protocol
def test_selfhost_async_job_protocol_and_legacy_mode(tmp_path: Path, monkeypatch) -> None:
    import asyncio

    import httpx

    from app.providers import selfhost_provider as sp

    monkeypatch.setattr(sp, "POLL_INTERVAL_SEC", 0.01)
    polls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/animate":
            return httpx.Response(200, json={"job_id": "j1"})
        if path == "/api/jobs/j1":
            polls["n"] += 1
            return httpx.Response(200, json={"status": "done" if polls["n"] >= 2 else "running"})
        if path == "/api/jobs/j1/result":
            return httpx.Response(200, content=b"VIDEO", headers={"content-type": "video/mp4"})
        if path == "/api/tryon":  # server kiểu cũ: trả thẳng file
            return httpx.Response(200, content=b"IMG", headers={"content-type": "image/jpeg"})
        return httpx.Response(404)

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            out = await sp._submit_and_wait(client, "http://gpu", "/api/animate", {}, {}, tmp_path / "v.mp4", "Wan", lambda m: None)
            assert out.read_bytes() == b"VIDEO"
            out2 = await sp._submit_and_wait(client, "http://gpu", "/api/tryon", {}, {}, tmp_path / "t.jpg", "VTON", lambda m: None)
            assert out2.read_bytes() == b"IMG"

    asyncio.run(run())
    assert polls["n"] == 2


# ---------------------------------------------------------------- auto segmentation (video dài hơn giới hạn engine)
def test_plan_segments_even_split() -> None:
    from app.services.media import plan_segments

    assert plan_segments(25, 30) == [(0.0, 25)]
    assert plan_segments(60, 30) == [(0.0, 30.0), (30.0, 30.0)]
    parts = plan_segments(65, 30)
    assert len(parts) == 3 and all(abs(length - 65 / 3) < 0.01 for _, length in parts)
    assert plan_segments(61, 20)[-1][1] > 15  # không có đoạn cuối lẻ quá ngắn


def test_cost_estimate_counts_each_segment() -> None:
    from app.services.pipeline import estimate_job_cost

    # Kling Pro $0.112/s, nền ảnh tối đa 10s → video 12s = 2 đoạn 6s (mỗi đoạn tính tối thiểu 5s)
    assert estimate_job_cost("skip", "fal_kling_v26_pro", 12, False, "image_bg") == round(0.112 * 12, 3)
    # 8s = 1 đoạn
    assert estimate_job_cost("skip", "fal_kling_v26_pro", 8, False, "image_bg") == round(0.112 * 8, 3)


def test_concat_keeps_exact_source_timing(tmp_path: Path) -> None:
    from app.services.media import concat_video_segments, probe_video_duration

    a = _mp4(tmp_path, name="a.mp4", duration=2)  # AI trả về ngắn hơn đoạn nguồn (3s) → giữ frame cuối
    b = _mp4(tmp_path, name="b.mp4", duration=4,  # AI trả về dài hơn + khác kích thước → cắt & scale
             extra=["-c:v", "libx264", "-pix_fmt", "yuv420p", "-s", "240x360"])
    out = concat_video_segments([(a, 3.0), (b, 2.5)], tmp_path / "joined.mp4")
    assert abs(probe_video_duration(out) - 5.5) < 0.15
    assert probe_video_codecs(out) == ("h264", False)


def test_long_video_is_split_processed_and_rejoined(tmp_path: Path) -> None:
    from app.services.media import probe_video_duration

    video = _mp4(tmp_path, name="long.mp4", duration=25)
    with TestClient(app) as client, video.open("rb") as vf:
        resp = client.post(
            "/api/jobs",
            files={"person_image": ("p.jpg", _jpeg(), "image/jpeg"), "driving_video": ("d.mp4", vf, "video/mp4")},
            # mock_motion xử lý tối đa 10s/lần → 25s phải được chia 3 đoạn rồi ghép lại
            data={"task_mode": "character_only", "motion_provider": "mock_motion", "background_mode": "image_bg",
                  "keep_audio": "true", "max_duration": "25"},
        )
        assert resp.status_code == 200, resp.text
        job_id = resp.json()["id"]
        import time
        for _ in range(240):
            data = client.get(f"/api/jobs/{job_id}").json()
            if data["status"] in ("completed", "failed"):
                break
            time.sleep(0.25)
        assert data["status"] == "completed", data.get("error")
        assert data["extra"].get("segments") == 3
        assert any("đoạn 3/3" in line for line in data["logs"])
        final_path = OUTPUTS_DIR / data["final_video_url"].removeprefix("/files/outputs/")
        assert abs(probe_video_duration(final_path) - 25) < 0.5  # đủ cả bài, không bị cắt còn 10s
        assert probe_video_codecs(final_path)[1] is True  # nhạc gốc của cả video đã được ghép lại
        client.delete(f"/api/jobs/{job_id}")


# ---------------------------------------------------------------- tăng độ nét video cuối
def _run_job(client: TestClient, video: Path, extra_data: dict) -> dict:
    import time

    with video.open("rb") as vf:
        resp = client.post(
            "/api/jobs",
            files={"person_image": ("p.jpg", _jpeg(), "image/jpeg"), "driving_video": ("d.mp4", vf, "video/mp4")},
            data={"task_mode": "character_only", "motion_provider": "mock_motion", "background_mode": "image_bg",
                  "max_duration": "5", **extra_data},
        )
    assert resp.status_code == 200, resp.text
    job_id = resp.json()["id"]
    for _ in range(240):
        data = client.get(f"/api/jobs/{job_id}").json()
        if data["status"] in ("completed", "failed"):
            return data
        time.sleep(0.25)
    raise TimeoutError(job_id)


def test_target_dimensions_never_downscale() -> None:
    from app.services.media import target_dimensions

    assert target_dimensions(540, 960, "1080p") == (1080, 1920)  # video dọc TikTok
    assert target_dimensions(1280, 720, "2160p") == (3840, 2160)
    assert target_dimensions(1080, 1920, "720p") == (1080, 1920)  # đã lớn hơn → giữ nguyên


def test_ffmpeg_enhance_upscales_and_keeps_audio(tmp_path: Path) -> None:
    from app.services.media import enhance_video_ffmpeg, probe_video_duration, probe_video_stream

    src = _mp4(tmp_path, duration=2)  # 320x480
    out = enhance_video_ffmpeg(src, tmp_path / "sharp.mp4", "720p")
    assert probe_video_stream(out)[:2] == (720, 1080)
    assert probe_video_codecs(out) == ("h264", True)
    assert abs(probe_video_duration(out) - probe_video_duration(src)) < 0.15


def test_default_job_sharpens_final_video_to_1080p(tmp_path: Path) -> None:
    from app.services.media import probe_video_stream

    with TestClient(app) as client:
        data = _run_job(client, _mp4(tmp_path), {})  # không gửi enhance_* → mặc định ffmpeg 1080p
        assert data["status"] == "completed", data.get("error")
        assert data["enhance_provider"] == "ffmpeg_sharpen" and data["extra"].get("enhanced") is True
        final_path = OUTPUTS_DIR / data["final_video_url"].removeprefix("/files/outputs/")
        assert min(probe_video_stream(final_path)[:2]) == 1080  # mock xuất 540x960 → 1080x1920
        assert probe_video_codecs(final_path)[1] is True
        client.delete(f"/api/jobs/{data['id']}")


def test_enhancement_failure_keeps_ai_video(tmp_path: Path, monkeypatch) -> None:
    from app.services import pipeline

    async def broken(*args, **kwargs):
        raise RuntimeError("upscaler down")

    monkeypatch.setattr(pipeline, "run_enhancement", broken)
    with TestClient(app) as client:
        data = _run_job(client, _mp4(tmp_path), {"enhance_provider": "fal_seedvr", "enhance_resolution": "2160p"})
        assert data["status"] == "completed", data.get("error")
        assert data["extra"].get("enhanced") is False
        assert any("tăng độ nét thất bại" in line for line in data["logs"])
        assert client.get(data["final_video_url"]).status_code == 200
        client.delete(f"/api/jobs/{data['id']}")


def test_invalid_enhance_options_rejected() -> None:
    with pytest.raises(JobConfigError):
        _resolve(enhance_provider="magic_upscaler")
    with pytest.raises(JobConfigError):
        _resolve(enhance_provider="ffmpeg_sharpen", enhance_resolution="8k")


def test_fal_upscalers_send_documented_parameters(tmp_path: Path, monkeypatch) -> None:
    import asyncio

    from app.models import RuntimeCredentials
    from app.providers import enhance_provider as ep

    calls = []

    def fake_subscribe(api_key, endpoint, uploads, arguments, log):
        calls.append((endpoint, set(uploads), dict(arguments)))
        return {"video": {"url": "https://fal.example/out.mp4"}}

    async def fake_download(url, dest):
        dest.write_bytes(b"x")
        return dest

    monkeypatch.setattr(ep, "_fal_upload_and_subscribe", fake_subscribe)
    monkeypatch.setattr(ep, "_download_file", fake_download)
    src = _mp4(tmp_path, duration=1)
    creds = RuntimeCredentials(fal_key="k")
    for pid in ("fal_seedvr", "fal_bytedance_upscaler", "fal_realesrgan"):
        asyncio.run(ep.run_enhancement(pid, src, tmp_path / f"{pid}.mp4", "1440p", creds, lambda m: None))

    seedvr, bytedance, realesrgan = calls
    assert seedvr[0] == "fal-ai/seedvr/upscale/video" and seedvr[1] == {"video_url"}
    assert seedvr[2]["upscale_mode"] == "target" and seedvr[2]["target_resolution"] == "1440p"
    assert bytedance[0] == "fal-ai/bytedance-upscaler/upscale/video"
    assert bytedance[2]["target_resolution"] == "2k" and bytedance[2]["enhancement_preset"] == "aigc"
    assert realesrgan[0] == "fal-ai/video-upscaler" and realesrgan[2] == {"scale": 2}
