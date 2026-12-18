from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Callable, Optional

from app.config import MOTION_PROVIDERS, OUTPUTS_DIR, VTON_PROVIDERS, find_motion_provider, provider_max_seconds
from app.models import BackgroundMode, GarmentCategory, JobRecord, JobStatus, RuntimeCredentials, TaskMode
from app.providers.base import BaseMotionProvider, BaseVTONProvider
from app.providers.faceswap_provider import (
    FaceFusionLocalProvider,
    FalPixVerseSwapProvider,
    InsightFaceLocalProvider,
)
from app.providers.fal_provider import (
    FalFashnVTONProvider,
    FalKlingMotionProvider,
    FalKlingVTONProvider,
    FalWanAnimateProvider,
)
from app.providers.hf_provider import HuggingFaceMotionProvider, HuggingFaceVTONProvider
from app.providers.mock_provider import MockMotionProvider, MockVTONProvider
from app.providers.selfhost_provider import SelfHostMotionProvider, SelfHostVTONProvider
from app.providers.viggle_provider import ViggleMotionProvider
from app.providers.enhance_provider import run_enhancement
from app.services.media import (
    download_video_from_url,
    extract_keyframe_from_video,
    concat_video_segments,
    mux_original_audio,
    normalize_image,
    plan_segments,
    probe_video_duration,
    split_video_segments,
    strip_audio,
    trim_video_if_needed,
)


class JobCancelled(Exception):
    """Raised (từ callback on_update) khi job đã bị người dùng xóa — dừng pipeline ngay."""


def get_vton_provider(provider_id: str) -> Optional[BaseVTONProvider]:
    mapping: dict[str, BaseVTONProvider] = {
        "fal_fashn": FalFashnVTONProvider(),
        "fal_kling_vton": FalKlingVTONProvider(),
        "hf_idm_vton": HuggingFaceVTONProvider("hf_idm_vton"),
        "hf_catvton": HuggingFaceVTONProvider("hf_catvton"),
        "selfhost_vton": SelfHostVTONProvider(),
        "mock_vton": MockVTONProvider(),
    }
    return mapping.get(provider_id)


def get_motion_provider(provider_id: str) -> BaseMotionProvider:
    mapping: dict[str, BaseMotionProvider] = {
        "insightface_local": InsightFaceLocalProvider(),
        "facefusion_local": FaceFusionLocalProvider(),
        "fal_pixverse_swap": FalPixVerseSwapProvider(),
        "fal_kling_v26_std": FalKlingMotionProvider("fal_kling_v26_std"),
        "fal_kling_v26_pro": FalKlingMotionProvider("fal_kling_v26_pro"),
        "fal_kling_v3_pro": FalKlingMotionProvider("fal_kling_v3_pro"),
        "fal_wan22_animate": FalWanAnimateProvider(),
        "viggle_mix": ViggleMotionProvider("mix"),
        "viggle_remake": ViggleMotionProvider("remake"),
        "hf_wan_animate": HuggingFaceMotionProvider(),
        "selfhost_wan": SelfHostMotionProvider(),
        "mock_motion": MockMotionProvider(),
    }
    if provider_id not in mapping:
        raise ValueError(f"Motion/FaceSwap provider không hợp lệ: {provider_id}")
    return mapping[provider_id]


# Các API video thường tính phí tối thiểu ~5s / clip — frontend dùng cùng hằng số qua /api/catalog
MIN_BILLABLE_SECONDS = 5.0


def estimate_job_cost(
    vton_id: str,
    motion_id: str,
    duration_sec: float,
    has_garment: bool,
    background_mode: str = "video_bg",
) -> float:
    vton_cost = 0.0
    if has_garment and vton_id != "skip":
        for p in VTON_PROVIDERS:
            if p["id"] == vton_id:
                vton_cost = float(p.get("estimated_cost_usd", 0.0))
                break

    motion_rate = 0.0
    seg_limit = None
    for p in MOTION_PROVIDERS:
        if p["id"] == motion_id:
            motion_rate = float(p.get("cost_per_sec_usd", 0.0))
            seg_limit = provider_max_seconds(p, background_mode)
            break

    # Video dài hơn giới hạn engine → nhiều đoạn, mỗi đoạn tính phí tối thiểu riêng
    segments = plan_segments(duration_sec, seg_limit or 0)
    billable = sum(max(length, MIN_BILLABLE_SECONDS) for _, length in segments)
    return round(vton_cost + motion_rate * billable, 3)


async def execute_dance_pipeline(
    job: JobRecord,
    job_dir: Path,
    person_raw_path: Optional[Path],
    garment_raw_path: Optional[Path],
    driving_video_raw_path: Optional[Path],
    creds: RuntimeCredentials,
    on_update: Callable[[JobRecord], None],
) -> JobRecord:
    """Run the complete 3-stage DanceSwap pipeline across all 4 TaskModes."""

    def log(msg: str) -> None:
        job.logs.append(msg)
        job.step_message = msg
        on_update(job)

    def to_rel_url(path: Path) -> str:
        # Chỉ thư mục outputs được phục vụ qua /files/outputs (không lộ jobs.json / models)
        rel = path.resolve().relative_to(OUTPUTS_DIR.resolve())
        return f"/files/outputs/{rel.as_posix()}"

    try:
        # ------------------------------------------------------------------
        # Stage 0: Prepare video (download TikTok/YouTube if URL) & images
        # ------------------------------------------------------------------
        job.status = JobStatus.DOWNLOADING
        job.progress = 8
        for warning in job.extra.get("warnings", []):
            log(f"Lưu ý: {warning}")

        if driving_video_raw_path is None or not driving_video_raw_path.exists():
            if not job.video_source_url:
                raise ValueError("Bạn cần tải lên 1 video nhảy hoặc dán link TikTok / YouTube.")
            driving_video_raw_path = await asyncio.to_thread(
                download_video_from_url, job.video_source_url, job_dir, log
            )

        job.progress = 16
        prepared_video, duration = await asyncio.to_thread(
            trim_video_if_needed,
            driving_video_raw_path,
            job_dir / "driving_trimmed.mp4",
            job.max_duration,
            job.start_time,
            log,
        )
        if duration <= 0:
            duration = await asyncio.to_thread(probe_video_duration, prepared_video)
        job.video_duration_sec = duration
        job.driving_video_url = to_rel_url(prepared_video)

        # Person image: either uploaded OR auto-extracted from driving video in `outfit_only` mode
        if person_raw_path is not None and person_raw_path.exists():
            log("Đang chuẩn hóa ảnh nhân vật...")
            person_clean = await asyncio.to_thread(
                normalize_image, person_raw_path, job_dir / "person_clean.jpg"
            )
        elif job.task_mode == TaskMode.OUTFIT_ONLY:
            extracted_frame = await asyncio.to_thread(
                extract_keyframe_from_video, prepared_video, job_dir / "extracted_person.jpg", 0.5, log
            )
            person_clean = await asyncio.to_thread(
                normalize_image, extracted_frame, job_dir / "person_clean.jpg"
            )
        else:
            raise ValueError("Chế độ này yêu cầu tải lên ảnh nhân vật (hoặc khuôn mặt).")

        job.person_image_url = to_rel_url(person_clean)

        garment_clean: Optional[Path] = None
        if garment_raw_path is not None and garment_raw_path.exists():
            garment_clean = await asyncio.to_thread(
                normalize_image, garment_raw_path, job_dir / "garment_clean.jpg"
            )
            job.garment_image_url = to_rel_url(garment_clean)
        elif job.task_mode == TaskMode.OUTFIT_ONLY:
            raise ValueError("Chế độ 'Chỉ Thay Quần Áo' yêu cầu tải lên ảnh bộ quần áo muốn thay.")

        job.estimated_cost_usd = estimate_job_cost(
            job.vton_provider,
            job.motion_provider,
            duration or 10.0,
            garment_clean is not None,
            BackgroundMode(job.background_mode).value,
        )
        job.progress = 24
        on_update(job)

        # ------------------------------------------------------------------
        # Stage 1: Optional Virtual Try-On
        # ------------------------------------------------------------------
        character_for_video = person_clean
        should_run_vton = (
            garment_clean is not None
            and job.vton_provider != "skip"
            and job.task_mode in (TaskMode.FULL_SWAP, TaskMode.OUTFIT_ONLY)
        )
        if should_run_vton:
            job.status = JobStatus.TRYON
            job.progress = 32
            log(f"Bước 1/3: Đang thay quần áo bằng `{job.vton_provider}`...")
            vton_provider = get_vton_provider(job.vton_provider)
            if vton_provider is None:
                raise ValueError(f"VTON provider không hợp lệ: {job.vton_provider}")

            tryon_out = job_dir / "tryon_result.jpg"
            character_for_video = await vton_provider.run_tryon(
                person_image=person_clean,
                garment_image=garment_clean,
                output_path=tryon_out,
                category=GarmentCategory(job.garment_category),
                creds=creds,
                log=log,
            )
            job.tryon_image_url = to_rel_url(character_for_video)
            job.progress = 52
            log("Bước 1/3 hoàn tất: Đã mặc bộ quần áo mới lên nhân vật!")
        else:
            job.progress = 42
            if job.task_mode == TaskMode.FACE_ONLY:
                log("Bước 1/3: Chế độ Chỉ Thay Mặt — giữ nguyên quần áo & thân hình video gốc.")
            else:
                log("Bước 1/3: Bỏ qua thay quần áo (giữ nguyên trang phục mặc định của nhân vật).")

        # ------------------------------------------------------------------
        # Stage 2: Motion Transfer / Face Swap / Character Swap
        # ------------------------------------------------------------------
        job.status = JobStatus.ANIMATING
        job.progress = 58
        log(f"Bước 2/3: Đang xử lý video bằng `{job.motion_provider}` (mode={job.task_mode.value})...")

        motion_provider = get_motion_provider(job.motion_provider)
        raw_video_path = job_dir / "generated_raw.mp4"
        bg_mode = BackgroundMode(job.background_mode)
        motion_cfg = find_motion_provider(job.motion_provider) or {}
        seg_limit = provider_max_seconds(motion_cfg, bg_mode.value)

        if seg_limit and duration > seg_limit + 0.25:
            # Video dài hơn giới hạn engine: chia đoạn → thay từng đoạn (cùng 1 ảnh nhân vật đã thay đồ)
            # → ghép lại đúng thời lượng gốc → Bước 3 ghép nhạc của CẢ video nên không lệch nhịp.
            seg_dir = job_dir / "segments"
            pieces = await asyncio.to_thread(split_video_segments, prepared_video, seg_dir, seg_limit, log)
            total = len(pieces)
            job.extra["segments"] = total
            generated: list[tuple[Path, float]] = []
            for idx, (seg_path, seg_duration) in enumerate(pieces, 1):
                log(f"Bước 2/3 — đoạn {idx}/{total} ({seg_duration:.1f}s) bằng `{job.motion_provider}`...")
                seg_out = seg_dir / f"generated_{idx:02d}.mp4"
                try:
                    await motion_provider.run_motion(
                        character_image=character_for_video,
                        driving_video=seg_path,
                        output_path=seg_out,
                        background_mode=bg_mode,
                        resolution=job.resolution,
                        prompt=job.prompt,
                        creds=creds,
                        log=log,
                    )
                except JobCancelled:
                    raise
                except Exception as exc:
                    raise RuntimeError(
                        f"Đoạn {idx}/{total} thất bại ({exc}). Các đoạn đã xong: {idx - 1}/{total}."
                    ) from exc
                generated.append((seg_out, seg_duration))
                job.progress = 58 + int(26 * idx / total)
                on_update(job)
            log(f"Đang ghép {total} đoạn đã thay thành 1 video hoàn chỉnh...")
            await asyncio.to_thread(concat_video_segments, generated, raw_video_path, log)
        else:
            await motion_provider.run_motion(
                character_image=character_for_video,
                driving_video=prepared_video,
                output_path=raw_video_path,
                background_mode=bg_mode,
                resolution=job.resolution,
                prompt=job.prompt,
                creds=creds,
                log=log,
            )
        job.raw_video_url = to_rel_url(raw_video_path)
        job.progress = 88

        # ------------------------------------------------------------------
        # Tăng độ nét / nâng độ phân giải (tùy chọn) — lỗi ở đây KHÔNG làm hỏng video AI đã tạo
        # ------------------------------------------------------------------
        video_for_audio = raw_video_path
        if job.enhance_provider and job.enhance_provider != "none":
            job.status = JobStatus.POSTPROCESSING
            on_update(job)
            enhanced_path = job_dir / "enhanced.mp4"
            try:
                video_for_audio = await run_enhancement(
                    job.enhance_provider, raw_video_path, enhanced_path, job.enhance_resolution, creds, log
                )
                job.extra["enhanced"] = True
            except JobCancelled:
                raise
            except Exception as exc:
                job.extra["enhanced"] = False
                log(f"Lưu ý: tăng độ nét thất bại ({exc}) — dùng video AI gốc chưa tăng nét.")
            job.progress = 94

        # ------------------------------------------------------------------
        # Stage 3: Audio Re-muxing & Finalize
        # ------------------------------------------------------------------
        job.status = JobStatus.POSTPROCESSING
        final_video_path = job_dir / "final_dance.mp4"
        if job.keep_audio:
            log("Bước 3/3: Đang ghép lại âm thanh gốc từ video TikTok/YouTube...")
            await asyncio.to_thread(mux_original_audio, video_for_audio, prepared_video, final_video_path, log)
        else:
            # Một số engine (FaceFusion, Kling, PixVerse) tự nhúng âm thanh → bỏ đi cho đúng lựa chọn
            await asyncio.to_thread(strip_audio, video_for_audio, final_video_path, log)
            log("Bước 3/3: Giữ nguyên video không ghép thêm nhạc gốc.")

        job.final_video_url = to_rel_url(final_video_path)
        job.status = JobStatus.COMPLETED
        job.progress = 100
        log("Hoàn tất! Video kết quả của bạn đã sẵn sàng để xem và tải xuống.")
        return job

    except JobCancelled:
        raise
    except Exception as exc:
        job.status = JobStatus.FAILED
        job.error = str(exc)
        job.logs.append(f"LỖI: {exc}")
        job.step_message = f"Thất bại: {exc}"
        on_update(job)
        return job
