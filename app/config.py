from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent
# DANCESWAP_DATA_DIR cho phép chạy test / nhiều instance mà không đụng vào data/ thật
DATA_DIR = Path(os.environ.get("DANCESWAP_DATA_DIR") or (BASE_DIR / "data")).resolve()
UPLOADS_DIR = DATA_DIR / "uploads"
OUTPUTS_DIR = DATA_DIR / "outputs"
MODELS_DIR = DATA_DIR / "models"
JOBS_FILE = DATA_DIR / "jobs.json"
STATIC_DIR = BASE_DIR / "static"

for _d in (DATA_DIR, UPLOADS_DIR, OUTPUTS_DIR, MODELS_DIR):
    _d.mkdir(parents=True, exist_ok=True)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    fal_key: str = ""
    viggle_api_key: str = ""
    hf_token: str = ""
    selfhost_gpu_url: str = ""
    facefusion_dir: str = ""
    host: str = "127.0.0.1"
    port: int = 8000
    # Độ dài tối đa của CẢ video được xử lý. Nếu dài hơn giới hạn của engine, video được
    # tự động chia đoạn → xử lý từng đoạn → ghép lại (xem app/services/pipeline.py).
    max_video_seconds: int = 120
    # Số job chạy song song tối đa (các job còn lại xếp hàng ở trạng thái "queued")
    max_concurrent_jobs: int = 1


settings = Settings()


# ==============================================================================
# 4 Task Modes with tailored Free & Paid model recommendations
# ==============================================================================

TASK_MODES: list[dict[str, Any]] = [
    {
        "id": "full_swap",
        "allowed_motion_categories": ["motion"],
        "name": "Thay Nhân Vật + Quần Áo",
        "short": "Đổi Người + Đồ",
        "badge": "Đầy đủ nhất",
        "description": "Tải ảnh người + ảnh quần áo (tùy chọn) + video nhảy. Thay cả nhân vật & trang phục, giữ đúng động tác nhảy + nhạc.",
        "needs_person": True,
        "needs_garment": "optional",
        "show_bg_modes": True,
        "default_vton": "fal_fashn",
        "default_motion": "fal_kling_v26_pro",
        "default_bg": "video_bg",
        "recommendations": [
            {
                "label": "Trả phí tốt nhất (Đề xuất)",
                "tier": "paid",
                "vton": "fal_fashn",
                "motion": "fal_kling_v26_pro",
                "bg": "video_bg",
                "note": "FASHN v1.5 + Kling v2.6 Pro — Khớp mặt, vải bay tự nhiên, tay chân mượt nhất.",
            },
            {
                "label": "Trả phí giữ nền TikTok + Ánh sáng thật",
                "tier": "paid",
                "vton": "fal_fashn",
                "motion": "fal_wan22_animate",
                "bg": "video_bg",
                "note": "FASHN v1.5 + Wan 2.2 Animate Replace (có Relighting LoRA khớp ánh sáng nền gốc).",
            },
            {
                "label": "Trả phí giá rẻ nhất",
                "tier": "paid",
                "vton": "fal_fashn",
                "motion": "viggle_mix",
                "bg": "video_bg",
                "note": "FASHN v1.5 + Viggle Mix (~$0.01/giây) — Tối ưu làm số lượng lớn.",
            },
            {
                "label": "Miễn phí Open-Source (HF Space / Colab)",
                "tier": "free",
                "vton": "hf_idm_vton",
                "motion": "hf_wan_animate",
                "bg": "video_bg",
                "note": "IDM-VTON + Wan 2.2 Animate miễn phí (hoặc chạy trên Colab GPU bằng notebook kèm sẵn).",
            },
        ],
    },
    {
        "id": "face_only",
        "allowed_motion_categories": ["face_swap"],
        "name": "Chỉ Thay Mặt (Face Swap)",
        "short": "Chỉ Thay Mặt",
        "badge": "Siêu nhẹ • Chạy CPU OK",
        "description": "Giữ nguyên dáng người, quần áo, bối cảnh và điệu nhảy gốc — chỉ thay khuôn mặt mới. Có thể chạy miễn phí ngay trên CPU máy bạn!",
        "needs_person": True,
        "needs_garment": "none",
        "show_bg_modes": False,
        "default_vton": "skip",
        "default_motion": "insightface_local",
        "default_bg": "video_bg",
        "recommendations": [
            {
                "label": "Miễn phí chạy ngay trên máy (Đề xuất)",
                "tier": "free",
                "vton": "skip",
                "motion": "insightface_local",
                "bg": "video_bg",
                "note": "InsightFace (inswapper_128 ONNX) — Miễn phí 100%, chạy được cả trên CPU không cần card đồ họa rời.",
            },
            {
                "label": "Miễn phí Pro (Có làm nét GFPGAN)",
                "tier": "free",
                "vton": "skip",
                "motion": "facefusion_local",
                "bg": "video_bg",
                "note": "FaceFusion CLI Local — Thêm bộ làm nét khuôn mặt GFPGAN/CodeFormer (cần cài FaceFusion trên máy).",
            },
            {
                "label": "Trả phí API (Nhanh & Mượt 720p)",
                "tier": "paid",
                "vton": "skip",
                "motion": "fal_pixverse_swap",
                "bg": "video_bg",
                "note": "PixVerse Video Swap (fal.ai) — Thay mặt/người tốc độ cao, tự hòa trộn ánh sáng & góc nghiêng.",
            },
        ],
    },
    {
        "id": "outfit_only",
        "allowed_motion_categories": ["motion"],
        "name": "Chỉ Thay Quần Áo trên Video",
        "short": "Chỉ Thay Đồ",
        "badge": "Giữ nguyên người gốc",
        "description": "Giữ nguyên khuôn mặt & nhân vật trong video TikTok/YouTube gốc, chỉ đổi bộ quần áo mới. Tự động lấy ảnh người nhảy từ video nếu bạn không tải ảnh nhân vật!",
        "needs_person": False,
        "needs_garment": "required",
        "show_bg_modes": True,
        "default_vton": "fal_fashn",
        "default_motion": "fal_wan22_animate",
        "default_bg": "video_bg",
        "recommendations": [
            {
                "label": "Trả phí tốt nhất (Đề xuất)",
                "tier": "paid",
                "vton": "fal_fashn",
                "motion": "fal_wan22_animate",
                "bg": "video_bg",
                "note": "Tự trích ảnh người từ video → FASHN v1.5 mặc đồ mới → Wan 2.2 Animate Replace giữ nguyên nền & ánh sáng.",
            },
            {
                "label": "Trả phí chuyển động nhanh sắc nét",
                "tier": "paid",
                "vton": "fal_kling_vton",
                "motion": "fal_kling_v26_pro",
                "bg": "video_bg",
                "note": "Kling Kolors VTON + Kling v2.6 Pro — Tà áo/váy chuyển động mượt khi nhảy nhanh.",
            },
            {
                "label": "Miễn phí Open-Source",
                "tier": "free",
                "vton": "hf_catvton",
                "motion": "hf_wan_animate",
                "bg": "video_bg",
                "note": "CatVTON + Wan 2.2 Animate trên Hugging Face Space hoặc Colab GPU miễn phí.",
            },
        ],
    },
    {
        "id": "character_only",
        "allowed_motion_categories": ["motion"],
        "name": "Chỉ Thay Nhân Vật (Giữ đồ mặc định)",
        "short": "Chỉ Đổi Người",
        "badge": "Không cần ảnh quần áo",
        "description": "Dùng ảnh nhân vật (giữ nguyên trang phục đang mặc trên ảnh) để nhảy theo đúng động tác của video TikTok/YouTube.",
        "needs_person": True,
        "needs_garment": "none",
        "show_bg_modes": True,
        "default_vton": "skip",
        "default_motion": "fal_kling_v26_pro",
        "default_bg": "image_bg",
        "recommendations": [
            {
                "label": "Trả phí chất lượng cao nhất (Đề xuất)",
                "tier": "paid",
                "vton": "skip",
                "motion": "fal_kling_v26_pro",
                "bg": "image_bg",
                "note": "Kling v2.6 Pro (hoặc Kling v3 Pro) — Bắt nhịp tay/chân và độ chân thực số 1.",
            },
            {
                "label": "Trả phí thay thẳng vào bối cảnh video gốc",
                "tier": "paid",
                "vton": "skip",
                "motion": "fal_wan22_animate",
                "bg": "video_bg",
                "note": "Wan 2.2 Animate Replace — Tự chỉnh ánh sáng nhân vật hòa nhập với phông nền TikTok/YouTube.",
            },
            {
                "label": "Trả phí rẻ nhất (~$0.01/giây)",
                "tier": "paid",
                "vton": "skip",
                "motion": "viggle_mix",
                "bg": "video_bg",
                "note": "Viggle Mix — Chuyên trị meme & dance TikTok với chi phí siêu rẻ.",
            },
            {
                "label": "Miễn phí Open-Source (Colab / HF Space)",
                "tier": "free",
                "vton": "skip",
                "motion": "selfhost_wan",
                "bg": "video_bg",
                "note": "Wan 2.2 Animate Open-Source chạy miễn phí qua Google Colab GPU hoặc Hugging Face Space.",
            },
        ],
    },
]


# ==============================================================================
# Catalog of all supported Virtual Try-On & Motion/FaceSwap Providers
# ==============================================================================

VTON_PROVIDERS: list[dict[str, Any]] = [
    {
        "id": "skip",
        "name": "Giữ quần áo mặc định (Không thay đồ)",
        "tier": "free",
        "price_label": "Miễn phí",
        "estimated_cost_usd": 0.0,
        "requires_key": None,
        "description": "Bỏ qua bước thay đồ, giữ nguyên trang phục trên ảnh nhân vật gốc.",
    },
    {
        "id": "fal_fashn",
        "name": "FASHN v1.5 (fal.ai) — Đề xuất tốt nhất",
        "tier": "paid",
        "price_label": "~$0.075 / ảnh",
        "estimated_cost_usd": 0.075,
        "requires_key": "fal_key",
        "endpoint": "fal-ai/fashn/tryon/v1.5",
        "description": "Tự nhận diện áo/quần/váy, giữ form vải và họa tiết chuẩn nhất cho thương mại.",
    },
    {
        "id": "fal_kling_vton",
        "name": "Kling Kolors Virtual Try-On (fal.ai)",
        "tier": "paid",
        "price_label": "~$0.07 / ảnh",
        "estimated_cost_usd": 0.07,
        "requires_key": "fal_key",
        "endpoint": "fal-ai/kling/v1-5/kolors-virtual-try-on",
        "description": "Ánh sáng và màu da tự nhiên, giữ nguyên dáng người và nền ảnh gốc.",
    },
    {
        "id": "hf_idm_vton",
        # Space IDM-VTON tự tạo mask cho thân trên (upper_body) — quần/váy liền sẽ không được thay đúng
        "category_warnings": {
            "bottoms": "IDM-VTON (HF Space) chỉ tự tạo mask phần thân trên — quần sẽ không được thay. Hãy dùng FASHN hoặc CatVTON.",
            "one-pieces": "IDM-VTON (HF Space) chỉ tự tạo mask phần thân trên — váy liền/đồ bộ sẽ bị thay thiếu. Hãy dùng FASHN hoặc CatVTON.",
        },
        "name": "IDM-VTON (Hugging Face Space — Miễn phí)",
        "tier": "free",
        "price_label": "Miễn phí (ZeroGPU)",
        "estimated_cost_usd": 0.0,
        "requires_key": None,
        "default_space": "yisol/IDM-VTON",
        "description": "Chạy miễn phí qua Hugging Face Space (có thể xếp hàng hoặc giới hạn lượt GPU).",
    },
    {
        "id": "hf_catvton",
        "name": "CatVTON / Leffa (Hugging Face Space — Miễn phí)",
        "tier": "free",
        "price_label": "Miễn phí (ZeroGPU)",
        "estimated_cost_usd": 0.0,
        "requires_key": None,
        "default_space": "zhengchong/CatVTON",
        "description": "Nhẹ và nhanh, hỗ trợ đổi Space ID (ví dụ: zhengchong/CatVTON hoặc franciszzj/Leffa).",
    },
    {
        "id": "selfhost_vton",
        "name": "Self-Host / Google Colab GPU (CatVTON / FASHN Open-Source)",
        "tier": "free",
        "price_label": "Miễn phí (GPU của bạn / Colab)",
        "estimated_cost_usd": 0.0,
        "requires_key": "selfhost_gpu_url",
        "description": "Kết nối tới notebook Google Colab hoặc server GPU chạy open-source của bạn.",
    },
    {
        "id": "mock_vton",
        "name": "Chế độ Demo / Test nhanh (Local Mock)",
        "tier": "free",
        "price_label": "Miễn phí (Offline)",
        "estimated_cost_usd": 0.0,
        "requires_key": None,
        "description": "Tạo ảnh preview ghép demo ngay lập tức để kiểm thử luồng app mà chưa cần API key.",
    },
]

MOTION_PROVIDERS: list[dict[str, Any]] = [
    {
        "id": "insightface_local",
        "name": "InsightFace Local (inswapper_128 ONNX) — Chỉ Thay Mặt • Chạy CPU OK",
        "tier": "free",
        "category": "face_swap",
        "price_label": "Miễn phí (Local CPU/GPU)",
        "cost_per_sec_usd": 0.0,
        "requires_key": None,
        "supported_bg_modes": ["video_bg"],
        "description": "Thay mặt cục bộ 100% miễn phí ngay trên máy tính (tự tải model inswapper_128 lần đầu, không cần GPU rời).",
    },
    {
        "id": "facefusion_local",
        "name": "FaceFusion CLI Local (+ GFPGAN làm nét mặt) — Chỉ Thay Mặt",
        "tier": "free",
        "category": "face_swap",
        "price_label": "Miễn phí (Local)",
        "cost_per_sec_usd": 0.0,
        "requires_key": "facefusion_dir",
        "supported_bg_modes": ["video_bg"],
        "description": "Gọi trực tiếp FaceFusion cài trên máy bạn, hỗ trợ face_swapper + face_enhancer làm nét mặt cực đẹp.",
    },
    {
        "id": "fal_pixverse_swap",
        "name": "PixVerse Video Swap (fal.ai) — Thay Mặt / Người nhanh qua Cloud",
        "tier": "paid",
        "category": "face_swap",
        "price_label": "~$0.05 / giây",
        "cost_per_sec_usd": 0.05,
        "requires_key": "fal_key",
        "endpoint": "fal-ai/pixverse/swap",
        "supported_bg_modes": ["video_bg"],
        "description": "API chuyên thay mặt/người trong video giữ nguyên bối cảnh, xử lý góc nghiêng & ánh sáng rất mượt.",
    },
    {
        "id": "fal_kling_v26_std",
        # fal.ai: character_orientation='image' tối đa 10s, 'video' tối đa 30s
        "max_seconds_by_bg": {"image_bg": 10, "video_bg": 30, "green_screen": 30},
        "bg_warnings": {
            "video_bg": "Kling Motion Control lấy nhân vật VÀ bối cảnh từ ảnh tham chiếu, không giữ nền video gốc. Muốn thay thẳng vào nền TikTok hãy chọn Wan 2.2 Animate (Replace).",
            "green_screen": "Kling không có tham số nền xanh — nền xanh chỉ được yêu cầu qua prompt nên không đảm bảo. Cách chắc chắn: tải ảnh nhân vật đã có sẵn nền xanh + chọn 'Nền ảnh gốc'.",
        },
        "name": "Kling v2.6 Motion Control [Standard] (fal.ai)",
        "tier": "paid",
        "category": "motion",
        "price_label": "~$0.07 / giây",
        "cost_per_sec_usd": 0.07,
        "requires_key": "fal_key",
        "endpoint": "fal-ai/kling-video/v2.6/standard/motion-control",
        "supported_bg_modes": ["image_bg", "video_bg", "green_screen"],
        "description": "Cân bằng rất tốt giữa chi phí và độ mượt động tác nhảy (tối đa 30s).",
    },
    {
        "id": "fal_kling_v26_pro",
        # fal.ai: character_orientation='image' tối đa 10s, 'video' tối đa 30s
        "max_seconds_by_bg": {"image_bg": 10, "video_bg": 30, "green_screen": 30},
        "bg_warnings": {
            "video_bg": "Kling Motion Control lấy nhân vật VÀ bối cảnh từ ảnh tham chiếu, không giữ nền video gốc. Muốn thay thẳng vào nền TikTok hãy chọn Wan 2.2 Animate (Replace).",
            "green_screen": "Kling không có tham số nền xanh — nền xanh chỉ được yêu cầu qua prompt nên không đảm bảo. Cách chắc chắn: tải ảnh nhân vật đã có sẵn nền xanh + chọn 'Nền ảnh gốc'.",
        },
        "name": "Kling v2.6 Motion Control [Pro] (fal.ai) — Đề xuất chất lượng cao",
        "tier": "paid",
        "category": "motion",
        "price_label": "~$0.112 / giây",
        "cost_per_sec_usd": 0.112,
        "requires_key": "fal_key",
        "endpoint": "fal-ai/kling-video/v2.6/pro/motion-control",
        "supported_bg_modes": ["image_bg", "video_bg", "green_screen"],
        "description": "Chuyển động tay chân nhanh, vật lý quần áo và giữ khuôn mặt cực kỳ sắc nét.",
    },
    {
        "id": "fal_kling_v3_pro",
        # fal.ai: character_orientation='image' tối đa 10s, 'video' tối đa 30s
        "max_seconds_by_bg": {"image_bg": 10, "video_bg": 30, "green_screen": 30},
        "bg_warnings": {
            "video_bg": "Kling Motion Control lấy nhân vật VÀ bối cảnh từ ảnh tham chiếu, không giữ nền video gốc. Muốn thay thẳng vào nền TikTok hãy chọn Wan 2.2 Animate (Replace).",
            "green_screen": "Kling không có tham số nền xanh — nền xanh chỉ được yêu cầu qua prompt nên không đảm bảo. Cách chắc chắn: tải ảnh nhân vật đã có sẵn nền xanh + chọn 'Nền ảnh gốc'.",
        },
        "name": "Kling v3 Motion Control [Pro] (fal.ai) — Cao cấp nhất",
        "tier": "paid",
        "category": "motion",
        "price_label": "~$0.168 / giây",
        "cost_per_sec_usd": 0.168,
        "requires_key": "fal_key",
        "endpoint": "fal-ai/kling-video/v3/pro/motion-control",
        "supported_bg_modes": ["image_bg", "video_bg", "green_screen"],
        "description": "Thế hệ Kling v3 mới nhất, độ chân thực điện ảnh cao nhất cho clip thương mại.",
    },
    {
        "id": "fal_wan22_animate",
        "bg_warnings": {
            "green_screen": "Wan 2.2 Animate trên fal.ai không có tham số prompt/nền xanh — sẽ chạy chế độ Move (nền lấy từ ảnh nhân vật). Muốn nền xanh hãy dùng ảnh nhân vật có sẵn nền xanh.",
        },
        "ignores_prompt": True,
        "name": "Wan 2.2 Animate 14B (fal.ai) — Tốt nhất khi thay người vào nền gốc",
        "tier": "paid",
        "category": "motion",
        "price_label": "~$0.05–$0.10 / giây",
        "cost_per_sec_usd": 0.08,
        "requires_key": "fal_key",
        "endpoint_move": "fal-ai/wan/v2.2-14b/animate/move",
        "endpoint_replace": "fal-ai/wan/v2.2-14b/animate/replace",
        "supported_bg_modes": ["image_bg", "video_bg", "green_screen"],
        "description": "Tự chuyển đổi giữa Move (giữ nền ảnh) và Replace (thay thẳng vào video TikTok/YouTube + Relighting).",
    },
    {
        "id": "viggle_mix",
        "name": "Viggle AI — Mix / Video Remix — Rẻ nhất cho video nhảy",
        "tier": "paid",
        "category": "motion",
        "price_label": "~$0.01 / giây",
        "cost_per_sec_usd": 0.01,
        "requires_key": "viggle_api_key",
        "supported_bg_modes": ["image_bg", "video_bg", "green_screen"],
        "description": "API chuyên trị dance motion transfer, tối ưu chi phí cho sản xuất số lượng lớn.",
    },
    {
        "id": "viggle_remake",
        "name": "Viggle AI — Remake (Thay người nâng cao)",
        "tier": "paid",
        "category": "motion",
        "price_label": "~$0.03 / giây",
        "cost_per_sec_usd": 0.03,
        "requires_key": "viggle_api_key",
        "supported_bg_modes": ["image_bg", "video_bg", "green_screen"],
        "description": "Thay nhân vật vào video lái có planner thông minh giúp giữ bối cảnh tự nhiên hơn.",
    },
    {
        "id": "hf_wan_animate",
        "max_seconds": 20,
        "bg_warnings": {
            "green_screen": "Space Wan Animate chỉ có 'Character Swap' (nền video) và 'Pose Retarget' (nền ảnh) — nền xanh sẽ chạy như 'Nền ảnh gốc'.",
        },
        "ignores_prompt": True,
        "name": "Wan 2.2 Animate (Hugging Face Space — Miễn phí)",
        "tier": "free",
        "category": "motion",
        "price_label": "Miễn phí (ZeroGPU)",
        "cost_per_sec_usd": 0.0,
        "requires_key": None,
        # Space chính thức "Wan-AI/Wan2.2-Animate" không còn công khai → dùng bản ZeroGPU công khai
        "default_space": "alexnasa/Wan2.2-Animate-ZEROGPU",
        "supported_bg_modes": ["image_bg", "video_bg", "green_screen"],
        "description": "Gọi miễn phí qua Hugging Face Space (có thể tùy chỉnh Space ID bất kỳ, thường giới hạn clip ngắn).",
    },
    {
        "id": "selfhost_wan",
        "bg_warnings": {
            "green_screen": "Wan 2.2 Animate open-source chỉ có Animation (nền ảnh) và Replacement (nền video) — nền xanh sẽ chạy như 'Nền ảnh gốc'.",
        },
        "name": "Self-Host / Google Colab GPU (Wan 2.2 Animate Open-Source)",
        "tier": "free",
        "category": "motion",
        "price_label": "Miễn phí (GPU của bạn / Colab / RunPod)",
        "cost_per_sec_usd": 0.0,
        "requires_key": "selfhost_gpu_url",
        "supported_bg_modes": ["image_bg", "video_bg", "green_screen"],
        "description": "Chạy hoàn toàn open-source Wan 2.2 Animate không giới hạn qua notebook Colab kèm sẵn.",
    },
    {
        "id": "mock_motion",
        "any_mode": True,  # engine demo offline dùng được cho mọi chế độ (kể cả Chỉ Thay Mặt)
        "max_seconds": 10,  # video demo tối đa 10s/clip → video dài hơn sẽ được chia đoạn như engine thật
        "name": "Chế độ Demo / Test nhanh (Local Mock + Ghép nhạc ffmpeg)",
        "tier": "free",
        "category": "motion",
        "price_label": "Miễn phí (Offline)",
        "cost_per_sec_usd": 0.0,
        "requires_key": None,
        "supported_bg_modes": ["image_bg", "video_bg", "green_screen"],
        "description": "Tạo video ghép kiểm thử cục bộ + giữ nguyên nhạc gốc để test toàn bộ app không tốn phí.",
    },
]

# ==============================================================================
# Bước 3 (tùy chọn): Tăng độ nét / nâng độ phân giải video cuối — chạy SAU khi AI tạo video,
# TRƯỚC khi ghép nhạc gốc. Lỗi ở bước này không làm hỏng job (giữ video AI chưa tăng nét).
# Tham số fal.ai đã đối chiếu trang API chính thức; fal.ai không công bố giá trên trang model.
# ==============================================================================

ENHANCE_RESOLUTIONS: list[dict[str, str]] = [
    {"id": "720p", "name": "720p (HD)"},
    {"id": "1080p", "name": "1080p (Full HD) — Khuyên dùng cho TikTok"},
    {"id": "1440p", "name": "1440p (2K)"},
    {"id": "2160p", "name": "2160p (4K)"},
]

ENHANCE_PROVIDERS: list[dict[str, Any]] = [
    {
        "id": "none",
        "name": "Không tăng nét (giữ nguyên video AI)",
        "tier": "free",
        "price_label": "Miễn phí",
        "cost_per_sec_usd": 0.0,
        "requires_key": None,
        "description": "Xuất thẳng video do AI tạo ra.",
    },
    {
        "id": "ffmpeg_sharpen",
        "name": "Làm nét + nâng độ phân giải (ffmpeg, chạy trên máy) — Đề xuất miễn phí",
        "tier": "free",
        "price_label": "Miễn phí (Local CPU)",
        "cost_per_sec_usd": 0.0,
        "requires_key": None,
        "description": "Khử nhiễu nhẹ → phóng to Lanczos tới độ phân giải đã chọn → làm nét (unsharp). Nhanh, không tạo chi tiết mới nhưng ảnh rõ và sắc hơn.",
    },
    {
        "id": "fal_seedvr",
        "name": "SeedVR2 Video Upscale (fal.ai) — AI tái tạo chi tiết, ổn định giữa các frame",
        "tier": "paid",
        "price_label": "Trả phí (xem giá trên fal.ai)",
        "cost_per_sec_usd": None,
        "requires_key": "fal_key",
        "endpoint": "fal-ai/seedvr/upscale/video",
        "description": "Upscale bằng AI với tính nhất quán theo thời gian (giảm nhấp nháy). Chọn độ phân giải đích 720p → 4K.",
    },
    {
        "id": "fal_bytedance_upscaler",
        "name": "ByteDance Video Upscaler (fal.ai) — preset dành cho video AI (aigc)",
        "tier": "paid",
        "price_label": "Trả phí (xem giá trên fal.ai)",
        "cost_per_sec_usd": None,
        "requires_key": "fal_key",
        "endpoint": "fal-ai/bytedance-upscaler/upscale/video",
        "description": "Tăng nét + upscale bằng BytePlus VOD với preset 'aigc' (cho nội dung AI tạo). Hỗ trợ 1080p / 2K / 4K.",
    },
    {
        "id": "fal_realesrgan",
        "name": "RealESRGAN Video Upscaler x2 (fal.ai)",
        "tier": "paid",
        "price_label": "Trả phí (xem giá trên fal.ai)",
        "cost_per_sec_usd": None,
        "requires_key": "fal_key",
        "endpoint": "fal-ai/video-upscaler",
        "description": "Phóng to x2 bằng RealESRGAN trên từng frame (không theo độ phân giải đích).",
    },
]

BACKGROUND_MODES: list[dict[str, Any]] = [
    {
        "id": "image_bg",
        "name": "1. Giữ nền của ảnh nhân vật",
        "short": "Nền ảnh gốc",
        "description": "Chỉ trích xuất đúng động tác nhảy từ video gốc, nhân vật nhảy ngay trong bối cảnh ảnh nhân vật.",
    },
    {
        "id": "video_bg",
        "name": "2. Thay vào bối cảnh video gốc",
        "short": "Nền video TikTok/YT",
        "description": "Thay nhân vật mới trực tiếp vào vị trí người nhảy trong video TikTok/YouTube, giữ nguyên bối cảnh, góc máy & ánh sáng.",
    },
    {
        "id": "green_screen",
        "name": "3. Nền xanh Chroma Key (Xóa/Ghép nền)",
        "short": "Nền xanh (Chroma)",
        "description": "Xuất nhân vật nhảy trên nền xanh lá chuẩn để bạn dễ tách nền, ghép phông bất kỳ trên CapCut/Premiere.",
    },
]


# ==============================================================================
# Helpers — một nguồn dữ liệu duy nhất cho backend (frontend đọc cùng catalog qua /api/catalog)
# ==============================================================================


def find_task_mode(mode_id: str) -> Optional[dict[str, Any]]:
    return next((m for m in TASK_MODES if m["id"] == mode_id), None)


def find_vton_provider(provider_id: str) -> Optional[dict[str, Any]]:
    return next((p for p in VTON_PROVIDERS if p["id"] == provider_id), None)


def find_motion_provider(provider_id: str) -> Optional[dict[str, Any]]:
    return next((p for p in MOTION_PROVIDERS if p["id"] == provider_id), None)


def provider_max_seconds(motion: dict[str, Any], background_mode: str) -> Optional[int]:
    by_bg = motion.get("max_seconds_by_bg") or {}
    if background_mode in by_bg:
        return int(by_bg[background_mode])
    value = motion.get("max_seconds")
    return int(value) if value else None


def find_enhance_provider(provider_id: str) -> Optional[dict[str, Any]]:
    return next((p for p in ENHANCE_PROVIDERS if p["id"] == provider_id), None)
