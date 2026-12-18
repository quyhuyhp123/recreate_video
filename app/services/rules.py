"""Quy tắc kết hợp Chế độ (TaskMode) × VTON × Engine chuyển động × Nền.

Đây là nơi DUY NHẤT backend quyết định một tổ hợp có hợp lệ hay không, đọc trực tiếp từ
catalog trong `app.config` (cùng dữ liệu frontend nhận qua /api/catalog).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from app.config import (
    ENHANCE_RESOLUTIONS,
    find_enhance_provider,
    find_motion_provider,
    find_task_mode,
    find_vton_provider,
    provider_max_seconds,
    settings,
)


class JobConfigError(ValueError):
    """Tổ hợp cấu hình không hợp lệ — trả về HTTP 400 cho người dùng."""


@dataclass
class ResolvedJobConfig:
    vton_provider: str
    motion_provider: str
    background_mode: str
    max_duration: int
    warnings: list[str] = field(default_factory=list)
    enhance_provider: str = "none"
    enhance_resolution: str = "1080p"


def resolve_job_config(
    task_mode: str,
    vton_provider: str,
    motion_provider: str,
    background_mode: str,
    garment_category: str,
    max_duration: int,
    has_person: bool,
    has_garment: bool,
    prompt: str = "",
    enhance_provider: str = "none",
    enhance_resolution: str = "1080p",
) -> ResolvedJobConfig:
    mode = find_task_mode(task_mode)
    if mode is None:
        raise JobConfigError(f"Chế độ không hợp lệ: {task_mode}")

    # ---- Ảnh đầu vào ----
    if mode.get("needs_person") and not has_person:
        raise JobConfigError("Vui lòng tải lên ảnh nhân vật / khuôn mặt cho chế độ này.")
    needs_garment = mode.get("needs_garment", "optional")
    if needs_garment == "required" and not has_garment:
        raise JobConfigError(f"Chế độ '{mode['name']}' yêu cầu tải lên ảnh bộ quần áo.")

    warnings: list[str] = []

    # ---- Engine chuyển động / thay mặt ----
    motion_id = (motion_provider or "").strip() or mode["default_motion"]
    motion = find_motion_provider(motion_id)
    if motion is None:
        raise JobConfigError(f"Engine chuyển động / thay mặt không hợp lệ: {motion_id}")
    allowed_cats = mode.get("allowed_motion_categories") or []
    if allowed_cats and not motion.get("any_mode") and motion.get("category") not in allowed_cats:
        if motion.get("category") == "face_swap":
            raise JobConfigError(
                f"Engine '{motion['name']}' chỉ thay khuôn mặt — không dùng được cho chế độ '{mode['name']}' "
                "(bộ quần áo / nhân vật mới sẽ bị mất). Hãy chọn một engine Chuyển Động hoặc chuyển sang chế độ 'Chỉ Thay Mặt'."
            )
        raise JobConfigError(
            f"Chế độ '{mode['name']}' chỉ thay khuôn mặt, nhưng '{motion['name']}' tạo lại toàn bộ video. "
            "Hãy chọn InsightFace / FaceFusion / PixVerse Swap."
        )

    # ---- Virtual Try-On ----
    if needs_garment == "none" or not has_garment:
        vton_id = "skip"
    else:
        vton_id = (vton_provider or "").strip() or mode["default_vton"]
        if vton_id == "skip":
            raise JobConfigError(
                "Bạn đã tải ảnh quần áo nhưng chọn 'Giữ quần áo mặc định' — bộ quần áo sẽ bị bỏ qua. "
                "Hãy chọn một mô hình Thay Quần Áo, hoặc xóa ảnh quần áo nếu muốn giữ đồ mặc định."
            )
        vton = find_vton_provider(vton_id)
        if vton is None:
            raise JobConfigError(f"Mô hình thay quần áo không hợp lệ: {vton_id}")
        cat_warn = (vton.get("category_warnings") or {}).get(garment_category)
        if cat_warn:
            warnings.append(cat_warn)

    # ---- Nền ----
    supported_bg = motion.get("supported_bg_modes") or ["image_bg", "video_bg", "green_screen"]
    bg = background_mode if mode.get("show_bg_modes", True) else supported_bg[0]
    if bg not in supported_bg:
        raise JobConfigError(f"Engine '{motion['name']}' không hỗ trợ chế độ nền '{bg}'.")
    bg_warn = (motion.get("bg_warnings") or {}).get(bg)
    if bg_warn:
        warnings.append(bg_warn)

    if prompt.strip() and motion.get("ignores_prompt"):
        warnings.append(f"'{motion['name']}' không nhận prompt — phần prompt bạn nhập sẽ được bỏ qua.")

    # ---- Độ dài video ----
    # Giới hạn của engine KHÔNG cắt bớt video nữa: phần dài hơn được tự chia đoạn rồi ghép lại.
    requested = int(max_duration)
    effective = max(3, min(requested, settings.max_video_seconds))
    if requested > effective:
        warnings.append(f"Độ dài tối đa cho phép là {settings.max_video_seconds}s — video sẽ được cắt còn {effective}s.")
    prov_limit: Optional[int] = provider_max_seconds(motion, bg)
    if prov_limit and effective > prov_limit:
        warnings.append(
            f"'{motion['name']}' xử lý tối đa {prov_limit}s mỗi lần — nếu video dài hơn, hệ thống sẽ tự chia thành "
            f"các đoạn ≤ {prov_limit}s, thay từng đoạn rồi ghép lại (chỗ nối giữa các đoạn có thể hơi giật nhẹ; "
            "phí tính theo từng đoạn)."
        )

    # ---- Tăng độ nét video cuối ----
    enhance_id = (enhance_provider or "").strip() or "none"
    if find_enhance_provider(enhance_id) is None:
        raise JobConfigError(f"Mô hình tăng nét không hợp lệ: {enhance_id}")
    if enhance_resolution not in {r["id"] for r in ENHANCE_RESOLUTIONS}:
        raise JobConfigError(f"Độ phân giải xuất không hợp lệ: {enhance_resolution}")

    return ResolvedJobConfig(
        enhance_provider=enhance_id,
        enhance_resolution=enhance_resolution,
        vton_provider=vton_id,
        motion_provider=motion_id,
        background_mode=bg,
        max_duration=effective,
        warnings=warnings,
    )
