from __future__ import annotations

import asyncio
import math
import os
import shutil
from pathlib import Path
from typing import Any, Callable

from PIL import Image

from app.config import settings
from app.models import BackgroundMode, GarmentCategory, RuntimeCredentials
from app.providers.base import BaseMotionProvider, BaseVTONProvider, LogCallback
from app.services.media import probe_video_duration


DEFAULT_IDM_VTON_SPACE = "yisol/IDM-VTON"
DEFAULT_CATVTON_SPACE = "zhengchong/CatVTON"
# Space chính thức "Wan-AI/Wan2.2-Animate" không còn công khai → bản ZeroGPU công khai (cùng mô hình Wan 2.2 Animate)
DEFAULT_WAN_ANIMATE_SPACE = "alexnasa/Wan2.2-Animate-ZEROGPU"


def _extract_file_from_gradio_result(result: Any) -> Path:
    """Gradio Spaces return str path, dict {'path'/'video'/'url'}, or nested tuples/lists."""
    if isinstance(result, str) and Path(result).exists():
        return Path(result)
    if isinstance(result, dict):
        for key in ("path", "video", "image", "value"):
            val = result.get(key)
            if isinstance(val, str) and Path(val).exists():
                return Path(val)
            if isinstance(val, dict):
                try:
                    return _extract_file_from_gradio_result(val)
                except RuntimeError:
                    continue
    if isinstance(result, (list, tuple)):
        for item in result:
            try:
                return _extract_file_from_gradio_result(item)
            except Exception:
                continue
    raise RuntimeError(f"Không trích xuất được file kết quả từ Hugging Face Space: {result}")


def _predict_with_fallback(
    space_id: str,
    primary: Callable[[], Any],
    fallback: Callable[[], Any],
    log: LogCallback,
) -> Any:
    """Gọi API chuẩn của Space; chỉ thử chữ ký dự phòng khi thất bại, và luôn báo lỗi GỐC.

    Trước đây mọi lỗi (hết quota ZeroGPU, Space đang ngủ...) bị nuốt rồi gọi lại sai chữ ký,
    khiến người dùng chỉ thấy lỗi "sai tham số" khó hiểu.
    """
    try:
        return primary()
    except Exception as primary_exc:
        log(f"Space `{space_id}` báo lỗi với API chuẩn ({type(primary_exc).__name__}) — thử chữ ký dự phòng...")
        try:
            return fallback()
        except Exception as fallback_exc:
            raise RuntimeError(
                f"Hugging Face Space `{space_id}` thất bại: {primary_exc} "
                f"(chữ ký dự phòng cũng lỗi: {fallback_exc}). Nếu Space hết quota ZeroGPU, hãy nhập HF Token "
                "hoặc chuyển sang Colab / engine trả phí."
            ) from primary_exc


class HuggingFaceVTONProvider(BaseVTONProvider):
    """Free Virtual Try-On via Hugging Face Spaces (IDM-VTON / CatVTON / Leffa)."""

    def __init__(self, variant: str = "hf_idm_vton") -> None:
        self.variant = variant

    def _run_sync(
        self,
        space_id: str,
        hf_token: str,
        person_image: Path,
        garment_image: Path,
        output_path: Path,
        category: GarmentCategory,
        log: LogCallback,
    ) -> Path:
        from gradio_client import Client, handle_file

        log(f"Đang kết nối miễn phí tới Hugging Face Space `{space_id}`...")
        client = Client(space_id, hf_token=hf_token or None)

        if self.variant == "hf_idm_vton":
            # yisol/IDM-VTON: start_tryon(dict, garm_img, garment_des, is_checked, is_checked_crop, denoise_steps, seed)
            log("Đang chạy IDM-VTON (có thể cần chờ hàng đợi ZeroGPU)...")
            result = _predict_with_fallback(
                space_id,
                lambda: client.predict(
                    dict={
                        "background": handle_file(str(person_image)),
                        "layers": [],
                        "composite": None,
                    },
                    garm_img=handle_file(str(garment_image)),
                    garment_des="fashionable outfit",
                    is_checked=True,
                    is_checked_crop=False,
                    denoise_steps=30,
                    seed=42,
                    api_name="/tryon",
                ),
                lambda: client.predict(handle_file(str(person_image)), handle_file(str(garment_image))),
                log,
            )
        else:
            # zhengchong/CatVTON: submit_function(person_image, cloth_image, cloth_type,
            #   num_inference_steps, guidance_scale, seed, show_type)
            # - person_image là ImageEditor: Space đọc layers[0] làm mask → phải gửi 1 mask trống
            #   (mask trống = để AutoMasker tự tạo mask theo cloth_type)
            # - show_type mặc định "input & mask & result" trả ảnh GHÉP so sánh → phải chọn "result only"
            cat_map = {
                GarmentCategory.AUTO: "upper",
                GarmentCategory.TOPS: "upper",
                GarmentCategory.BOTTOMS: "lower",
                GarmentCategory.ONE_PIECES: "overall",
            }
            cloth_type = cat_map.get(category, "upper")
            blank_mask = output_path.parent / "catvton_blank_mask.png"
            with Image.open(person_image) as img:
                Image.new("L", img.size, 0).save(blank_mask)
            log(f"Đang chạy `{space_id}` (loại đồ: {cloth_type})...")
            result = _predict_with_fallback(
                space_id,
                lambda: client.predict(
                    person_image={
                        "background": handle_file(str(person_image)),
                        "layers": [handle_file(str(blank_mask))],
                        "composite": None,
                    },
                    cloth_image=handle_file(str(garment_image)),
                    cloth_type=cloth_type,
                    num_inference_steps=50,
                    guidance_scale=2.5,
                    seed=42,
                    show_type="result only",
                    api_name="/submit_function",
                ),
                # Space khác (vd. Leffa) có tên endpoint / chữ ký khác
                lambda: client.predict(handle_file(str(person_image)), handle_file(str(garment_image))),
                log,
            )

        src_path = _extract_file_from_gradio_result(result)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(src_path) as out_img:
            # Space có thể trả PNG/WEBP — lưu đúng JPEG để bước 2 upload đúng định dạng
            out_img.convert("RGB").save(output_path, format="JPEG", quality=94)
        log("Hugging Face VTON hoàn tất!")
        return output_path

    async def run_tryon(
        self,
        person_image: Path,
        garment_image: Path,
        output_path: Path,
        category: GarmentCategory,
        creds: RuntimeCredentials,
        log: LogCallback,
    ) -> Path:
        if self.variant == "hf_idm_vton":
            space_id = (creds.hf_idm_vton_space or DEFAULT_IDM_VTON_SPACE).strip()
        else:
            space_id = (creds.hf_vton_space or DEFAULT_CATVTON_SPACE).strip()
        hf_token = (creds.hf_token or settings.hf_token or os.environ.get("HF_TOKEN", "")).strip()
        return await asyncio.to_thread(
            self._run_sync,
            space_id,
            hf_token,
            person_image,
            garment_image,
            output_path,
            category,
            log,
        )


class HuggingFaceMotionProvider(BaseMotionProvider):
    """Free Video Motion Transfer via Hugging Face Space (Wan 2.2 Animate)."""

    def _run_sync(
        self,
        space_id: str,
        hf_token: str,
        character_image: Path,
        driving_video: Path,
        output_path: Path,
        background_mode: BackgroundMode,
        resolution: str,
        log: LogCallback,
    ) -> Path:
        from gradio_client import Client, handle_file

        log(f"Đang kết nối miễn phí tới Hugging Face Space `{space_id}`...")
        client = Client(space_id, hf_token=hf_token or None)

        replace = background_mode == BackgroundMode.VIDEO_BG
        duration = probe_video_duration(driving_video) or 5.0
        max_duration_s = int(max(2, min(20, math.ceil(duration))))
        rc_str = "Character Swap" if replace else "Pose Retarget"
        res_choice = "Medium Res" if resolution in ("720p", "1080p") else "Low Res"
        log(
            f"Đang chạy Wan 2.2 Animate trên Hugging Face ({rc_str}, {res_choice}, {max_duration_s}s). "
            "Quá trình xếp hàng ZeroGPU có thể mất 2–5 phút..."
        )

        def _legacy() -> Any:
            # Chữ ký cũ cho các Space Wan Animate cộng đồng khác
            try:
                return client.predict(
                    handle_file(str(character_image)),
                    {"video": handle_file(str(driving_video))},
                    "replace" if replace else "animation",
                    api_name="/predict",
                )
            except Exception:
                return client.predict(handle_file(str(character_image)), handle_file(str(driving_video)))

        # alexnasa/Wan2.2-Animate-ZEROGPU: animate_scene(input_video, max_duration_s, edited_frame,
        #   rc_str ∈ {"Character Swap","Pose Retarget"}, resolution_choice ∈ {"Low Res","Medium Res"})
        result = _predict_with_fallback(
            space_id,
            lambda: client.predict(
                {"video": handle_file(str(driving_video))},
                max_duration_s,
                handle_file(str(character_image)),
                rc_str,
                res_choice,
                api_name="/animate_scene",
            ),
            _legacy,
            log,
        )

        src_path = _extract_file_from_gradio_result(result)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_path, output_path)
        log("Hugging Face Space đã xuất video thành công!")
        return output_path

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
        space_id = (creds.hf_motion_space or DEFAULT_WAN_ANIMATE_SPACE).strip()
        hf_token = (creds.hf_token or settings.hf_token or os.environ.get("HF_TOKEN", "")).strip()
        return await asyncio.to_thread(
            self._run_sync,
            space_id,
            hf_token,
            character_image,
            driving_video,
            output_path,
            background_mode,
            resolution,
            log,
        )
