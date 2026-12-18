from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
from pathlib import Path
from typing import Optional

import httpx

from app.config import MODELS_DIR, settings
from app.models import BackgroundMode, RuntimeCredentials
from app.providers.base import BaseMotionProvider, LogCallback
from app.providers.fal_provider import _download_file, _fal_upload_and_subscribe, _resolve_fal_key
from app.services.media import get_ffmpeg_exe


INSWAPPER_URLS = [
    "https://huggingface.co/ezioruan/inswapper_128.onnx/resolve/main/inswapper_128.onnx",
    "https://huggingface.co/CountFloyd/deepfake/resolve/main/inswapper_128.onnx",
]


def _ensure_inswapper_model(log: LogCallback) -> Path:
    """Download inswapper_128.onnx into data/models/ on first use."""
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    model_path = MODELS_DIR / "inswapper_128.onnx"
    if model_path.exists() and model_path.stat().st_size > 100_000_000:
        return model_path

    log("Chưa có model `inswapper_128.onnx` (~554MB). Đang tự động tải về thư mục data/models/...")
    last_err: Optional[Exception] = None
    for url in INSWAPPER_URLS:
        try:
            with httpx.Client(follow_redirects=True, timeout=600.0) as client:
                with client.stream("GET", url) as resp:
                    resp.raise_for_status()
                    tmp_path = model_path.with_suffix(".tmp")
                    with tmp_path.open("wb") as f:
                        for chunk in resp.iter_bytes(chunk_size=1024 * 256):
                            f.write(chunk)
                    tmp_path.replace(model_path)
            log("Đã tải xong `inswapper_128.onnx`!")
            return model_path
        except Exception as exc:
            last_err = exc
            log(f"Không tải được từ {url}, thử nguồn dự phòng...")

    raise RuntimeError(
        f"Không thể tự tải `inswapper_128.onnx` ({last_err}). "
        f"Bạn có thể tải thủ công file `inswapper_128.onnx` và đặt vào: {model_path}"
    )


class InsightFaceLocalProvider(BaseMotionProvider):
    """
    100% Free Local Face Swap using InsightFace (buffalo_l + inswapper_128.onnx).
    Works on CPU (no NVIDIA GPU required!) or automatically accelerates with CUDA if available.
    """

    def _run_sync(
        self,
        source_face_image: Path,
        driving_video: Path,
        output_path: Path,
        log: LogCallback,
    ) -> Path:
        try:
            import cv2
            import insightface
            import onnxruntime as ort
            from insightface.app import FaceAnalysis
        except ImportError as exc:
            raise RuntimeError(
                "Chưa cài đầy đủ `insightface`, `onnxruntime`, `opencv-python`. "
                "Xem hướng dẫn trong README.md hoặc chạy cài đặt InsightFace wheel cho Python 3.12."
            ) from exc

        available = ort.get_available_providers()
        providers = ["CUDAExecutionProvider", "CPUExecutionProvider"] if "CUDAExecutionProvider" in available else ["CPUExecutionProvider"]
        ctx_id = 0 if "CUDAExecutionProvider" in available else -1
        log(f"[InsightFace Local] Khởi tạo bộ nhận diện khuôn mặt (backend: {providers[0]})...")

        model_path = _ensure_inswapper_model(log)

        face_app = FaceAnalysis(name="buffalo_l", providers=providers)
        face_app.prepare(ctx_id=ctx_id, det_size=(640, 640))

        swapper = insightface.model_zoo.get_model(str(model_path), providers=providers)

        src_img = cv2.imread(str(source_face_image))
        if src_img is None:
            raise RuntimeError(f"Không đọc được ảnh khuôn mặt nguồn: {source_face_image}")

        src_faces = face_app.get(src_img)
        if not src_faces:
            raise RuntimeError("Không phát hiện được khuôn mặt nào trong ảnh nhân vật nguồn. Hãy dùng ảnh rõ mặt chính diện.")
        # Pick largest face in source image
        src_face = max(src_faces, key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]))

        cap = cv2.VideoCapture(str(driving_video))
        if not cap.isOpened():
            raise RuntimeError(f"Không mở được video đầu vào: {driving_video}")

        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0

        raw_avi = output_path.with_suffix(".raw.mp4")
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(str(raw_avi), fourcc, fps, (width, height))

        log(f"[InsightFace Local] Đang thay mặt từng khung hình ({total_frames or '?'} frames, {fps:.1f} FPS)...")
        frame_idx = 0
        swapped_count = 0
        try:
            while True:
                ret, frame = cap.read()
                if not ret:
                    break
                faces = face_app.get(frame)
                if faces:
                    # Swap the primary (largest) dancer face in frame
                    target_face = max(faces, key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]))
                    frame = swapper.get(frame, target_face, src_face, paste_back=True)
                    swapped_count += 1
                writer.write(frame)
                frame_idx += 1
                if frame_idx % 30 == 0:
                    pct = f" ({int(frame_idx / total_frames * 100)}%)" if total_frames > 0 else ""
                    log(f"[InsightFace Local] Đã xử lý {frame_idx}/{total_frames or '?'} frames{pct}...")
        finally:
            cap.release()
            writer.release()

        log(f"[InsightFace Local] Xử lý xong {frame_idx} frames (đã thay mặt {swapped_count} frames). Đang nén H.264...")
        ffmpeg = get_ffmpeg_exe()
        cmd = [
            ffmpeg,
            "-y",
            "-i",
            str(raw_avi),
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(output_path),
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="ignore")
        if raw_avi.exists():
            raw_avi.unlink(missing_ok=True)
        if res.returncode != 0:
            raise RuntimeError(f"Lỗi nén video H.264 sau InsightFace: {res.stderr[-400:]}")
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
        return await asyncio.to_thread(self._run_sync, character_image, driving_video, output_path, log)


class FaceFusionLocalProvider(BaseMotionProvider):
    """
    Runs local FaceFusion CLI (`facefusion.py headless-run`) with face_swapper + optional face_enhancer (GFPGAN).
    User installs FaceFusion locally and sets FACEFUSION_DIR in Settings or .env.
    """

    def _resolve_facefusion_cmd(self, creds: RuntimeCredentials) -> list[str]:
        ff_dir = (creds.facefusion_dir or settings.facefusion_dir or os.environ.get("FACEFUSION_DIR", "")).strip()
        if ff_dir:
            ff_path = Path(ff_dir)
            script = ff_path / "facefusion.py"
            if script.exists():
                # Check if FaceFusion has its own venv inside ff_dir
                for py_cand in (
                    ff_path / ".venv" / "Scripts" / "python.exe",
                    ff_path / "venv" / "Scripts" / "python.exe",
                ):
                    if py_cand.exists():
                        return [str(py_cand), str(script)]
                return ["python", str(script)]

        cli = shutil.which("facefusion")
        if cli:
            return [cli]

        raise ValueError(
            "Chưa tìm thấy FaceFusion trên máy! Hãy tải repo https://github.com/facefusion/facefusion, "
            "sau đó nhập đường dẫn thư mục chứa `facefusion.py` vào mục Cài đặt -> FaceFusion Directory "
            "(hoặc chuyển sang engine `InsightFace Local` để chạy trực tiếp ngay trong dự án này)."
        )

    def _run_sync(
        self,
        source_face_image: Path,
        driving_video: Path,
        output_path: Path,
        creds: RuntimeCredentials,
        log: LogCallback,
    ) -> Path:
        base_cmd = self._resolve_facefusion_cmd(creds)
        processors = ["face_swapper", "face_enhancer"] if creds.enable_face_enhance else ["face_swapper"]
        cmd = [
            *base_cmd,
            "headless-run",
            "-s",
            str(source_face_image),
            "-t",
            str(driving_video),
            "-o",
            str(output_path),
            "--processors",
            *processors,
            "--face-swapper-model",
            "inswapper_128_fp16",
            "--output-video-encoder",
            "libx264",
        ]
        log(f"[FaceFusion Local] Đang chạy: {' '.join(processors)}...")
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="ignore")
        if res.returncode != 0 or not output_path.exists():
            raise RuntimeError(f"FaceFusion chạy thất bại:\n{res.stdout[-800:]}")
        log("[FaceFusion Local] Hoàn tất thay mặt + nâng nét khuôn mặt!")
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
        return await asyncio.to_thread(
            self._run_sync, character_image, driving_video, output_path, creds, log
        )


class FalPixVerseSwapProvider(BaseMotionProvider):
    """Paid cloud Video Face/Person Swap via fal.ai (`fal-ai/pixverse/swap`)."""

    ENDPOINT = "fal-ai/pixverse/swap"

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
        res_map = {"480p": "540p", "720p": "720p", "1080p": "720p"}
        args = {
            "mode": "person",
            "resolution": res_map.get(resolution, "720p"),
        }
        log(f"PixVerse Video Swap (fal.ai) — độ phân giải {args['resolution']}...")
        result = await asyncio.to_thread(
            _fal_upload_and_subscribe,
            api_key,
            self.ENDPOINT,
            {"image_url": character_image, "video_url": driving_video},
            args,
            log,
        )
        video_obj = result.get("video") or {}
        video_url = video_obj.get("url") if isinstance(video_obj, dict) else result.get("video_url")
        if not video_url:
            raise RuntimeError(f"PixVerse Swap không trả về video URL: {result}")
        log("PixVerse Swap hoàn tất! Đang tải video về máy...")
        return await _download_file(video_url, output_path)
