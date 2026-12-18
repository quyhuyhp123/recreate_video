from __future__ import annotations

import base64
import math
import mimetypes
import re
import shutil
import subprocess
from pathlib import Path
from typing import Callable, Optional

from PIL import Image


def get_ffmpeg_exe() -> str:
    """Return path to ffmpeg executable (system PATH or bundled imageio-ffmpeg)."""
    sys_ffmpeg = shutil.which("ffmpeg")
    if sys_ffmpeg:
        return sys_ffmpeg
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:
        raise RuntimeError(
            "Không tìm thấy ffmpeg. Hãy chạy `pip install imageio-ffmpeg` hoặc cài ffmpeg vào PATH."
        ) from exc


def probe_video_duration(video_path: Path) -> float:
    """Read video duration in seconds using ffmpeg stderr parsing (works without ffprobe)."""
    ffmpeg = get_ffmpeg_exe()
    proc = subprocess.run(
        [ffmpeg, "-i", str(video_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="ignore",
    )
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr)
    if not match:
        return 0.0
    hours, minutes, seconds = float(match.group(1)), float(match.group(2)), float(match.group(3))
    return round(hours * 3600 + minutes * 60 + seconds, 2)


def probe_video_codecs(video_path: Path) -> tuple[str, bool]:
    """Return (video_codec, has_audio) parsed from ffmpeg stderr — e.g. ('h264', True)."""
    ffmpeg = get_ffmpeg_exe()
    proc = subprocess.run(
        [ffmpeg, "-i", str(video_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="ignore",
    )
    m = re.search(r"Stream #\S+.*?Video:\s*([a-zA-Z0-9_]+)", proc.stderr)
    return (m.group(1).lower() if m else ""), ("Audio:" in proc.stderr)


def trim_video_if_needed(
    input_path: Path,
    output_path: Path,
    max_duration: int,
    start_time: float = 0.0,
    log: Optional[Callable[[str], None]] = None,
) -> tuple[Path, float]:
    """Trim driving video starting at start_time for up to max_duration seconds.

    Cũng chuẩn hóa về H.264/yuv420p MP4 khi video gốc là .mov/.webm/HEVC... để mọi
    provider (fal, Viggle, HF Space, Colab) và trình duyệt đều đọc được.
    """
    duration = probe_video_duration(input_path)
    if duration > 0 and start_time >= duration - 0.5:
        raise ValueError(
            f"Thời điểm bắt đầu ({start_time:.1f}s) vượt quá độ dài video gốc ({duration:.1f}s). "
            "Hãy giảm ô 'Bắt đầu từ (giây)'."
        )
    needs_trim = start_time > 0.05 or (max_duration > 0 and duration > max_duration + 0.25)
    vcodec, _ = probe_video_codecs(input_path)
    needs_transcode = input_path.suffix.lower() != ".mp4" or vcodec != "h264"

    if needs_trim or needs_transcode:
        if log:
            if start_time > 0:
                log(f"Cắt video từ giây {start_time:.1f}s (tối đa {max_duration}s) bằng ffmpeg...")
            elif needs_trim:
                log(f"Video gốc dài {duration:.1f}s -> tự động cắt còn {max_duration}s để tối ưu chi phí & tốc độ.")
            else:
                log(f"Chuẩn hóa video ({input_path.suffix or '?'} / {vcodec or 'không rõ codec'}) sang H.264 MP4...")
        ffmpeg = get_ffmpeg_exe()
        cmd = [ffmpeg, "-y"]
        if start_time > 0:
            cmd += ["-ss", f"{start_time:.2f}"]
        cmd += ["-i", str(input_path)]
        if max_duration > 0 and needs_trim:
            cmd += ["-t", str(max_duration)]
        cmd += [
            "-map",
            "0:v:0",
            "-map",
            "0:a:0?",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-movflags",
            "+faststart",
            str(output_path),
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="ignore")
        if res.returncode != 0:
            raise RuntimeError(f"Lỗi cắt video bằng ffmpeg: {res.stderr[-400:]}")
        new_dur = probe_video_duration(output_path) or float(min(max_duration, duration or max_duration))
        return output_path, new_dur

    return input_path, duration


def extract_keyframe_from_video(
    video_path: Path,
    output_image: Path,
    timestamp_sec: float = 0.5,
    log: Optional[Callable[[str], None]] = None,
) -> Path:
    """Extract a clean representative person frame from the video (used in `outfit_only` mode)."""
    ffmpeg = get_ffmpeg_exe()
    duration = probe_video_duration(video_path)
    ts = min(timestamp_sec, max(0.0, duration * 0.25)) if duration > 0 else 0.0
    if log:
        log(f"Đang trích xuất ảnh người nhảy từ video gốc (tại giây {ts:.2f}s) để thực hiện thay quần áo...")
    cmd = [
        ffmpeg,
        "-y",
        "-ss",
        f"{ts:.2f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-q:v",
        "2",
        str(output_image),
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="ignore")
    if res.returncode != 0 or not output_image.exists():
        raise RuntimeError(f"Không trích xuất được khung hình từ video gốc: {res.stderr[-300:]}")
    return output_image


def mux_original_audio(
    generated_video: Path,
    source_video: Path,
    output_video: Path,
    log: Optional[Callable[[str], None]] = None,
) -> Path:
    """Attach the original audio track from the TikTok/YouTube driving video onto the generated AI video."""
    ffmpeg = get_ffmpeg_exe()
    probe = subprocess.run(
        [ffmpeg, "-i", str(source_video)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        errors="ignore",
    )
    has_audio = "Audio:" in probe.stderr
    if not has_audio:
        if log:
            log("Video gốc không có track âm thanh, giữ nguyên video AI.")
        shutil.copy2(generated_video, output_video)
        return output_video

    cmd = [
        ffmpeg,
        "-y",
        "-i",
        str(generated_video),
        "-i",
        str(source_video),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        "-movflags",
        "+faststart",
        str(output_video),
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="ignore")
    if res.returncode != 0:
        cmd_reencode = [
            ffmpeg,
            "-y",
            "-i",
            str(generated_video),
            "-i",
            str(source_video),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            "-movflags",
            "+faststart",
            str(output_video),
        ]
        res2 = subprocess.run(
            cmd_reencode, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="ignore"
        )
        if res2.returncode != 0:
            if log:
                log("Không thể ghép audio gốc, giữ video đầu ra không sửa đổi.")
            shutil.copy2(generated_video, output_video)
            return output_video

    if log:
        log("Đã ghép lại nhạc gốc từ video TikTok/YouTube vào kết quả thành công.")
    return output_video


def probe_video_stream(video_path: Path) -> tuple[int, int, float]:
    """Return (width, height, fps) of the first video stream (0 when unknown)."""
    ffmpeg = get_ffmpeg_exe()
    proc = subprocess.run(
        [ffmpeg, "-i", str(video_path)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="ignore",
    )
    line = next((ln for ln in proc.stderr.splitlines() if "Video:" in ln), "")
    size = re.search(r",\s*(\d{2,5})x(\d{2,5})", line)
    fps = re.search(r"([\d.]+)\s*fps", line)
    return (
        int(size.group(1)) if size else 0,
        int(size.group(2)) if size else 0,
        float(fps.group(1)) if fps else 0.0,
    )


def plan_segments(total_duration: float, max_segment_seconds: float) -> list[tuple[float, float]]:
    """Chia đều video thành ít đoạn nhất có thể, mỗi đoạn <= max_segment_seconds.

    Chia đều (60s / giới hạn 30s → 2×30s; 65s → 3×21.7s) để không có đoạn cuối quá ngắn
    (nhiều API từ chối clip < 3s và vẫn tính phí tối thiểu cho mỗi clip).
    Trả về danh sách (start, duration).
    """
    if max_segment_seconds <= 0 or total_duration <= max_segment_seconds + 0.25:
        return [(0.0, total_duration)]
    count = math.ceil(total_duration / max_segment_seconds - 1e-6)
    each = total_duration / count
    segments = []
    for i in range(count):
        start = i * each
        length = total_duration - start if i == count - 1 else each
        segments.append((round(start, 3), round(length, 3)))
    return segments


def split_video_segments(
    video_path: Path,
    out_dir: Path,
    max_segment_seconds: float,
    log: Optional[Callable[[str], None]] = None,
) -> list[tuple[Path, float]]:
    """Cắt video thành các đoạn <= max_segment_seconds (re-encode để cắt chính xác từng frame)."""
    duration = probe_video_duration(video_path)
    plan = plan_segments(duration, max_segment_seconds)
    out_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg = get_ffmpeg_exe()
    pieces: list[tuple[Path, float]] = []
    if log:
        log(f"Video dài {duration:.1f}s vượt giới hạn {max_segment_seconds:.0f}s của engine "
            f"→ tự động chia thành {len(plan)} đoạn (~{plan[0][1]:.1f}s/đoạn).")
    for idx, (start, length) in enumerate(plan, 1):
        seg_path = out_dir / f"source_{idx:02d}.mp4"
        cmd = [
            ffmpeg, "-y", "-ss", f"{start:.3f}", "-i", str(video_path), "-t", f"{length:.3f}",
            "-map", "0:v:0", "-map", "0:a:0?",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(seg_path),
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="ignore")
        if res.returncode != 0:
            raise RuntimeError(f"Lỗi cắt đoạn {idx}/{len(plan)} bằng ffmpeg: {res.stderr[-400:]}")
        pieces.append((seg_path, probe_video_duration(seg_path) or length))
    return pieces


def concat_video_segments(
    segments: list[tuple[Path, float]],
    output_video: Path,
    log: Optional[Callable[[str], None]] = None,
) -> Path:
    """Ghép các đoạn AI đã tạo thành 1 video (không audio), đúng thứ tự & đúng thời lượng gốc.

    - Đưa mọi đoạn về cùng kích thước / fps của đoạn đầu tiên (engine có thể trả kích thước hơi khác nhau).
    - Mỗi đoạn được ép đúng thời lượng đoạn nguồn tương ứng: dài hơn thì cắt bớt, ngắn hơn thì giữ
      frame cuối — nhờ vậy nhạc gốc ghép ở Bước 3 khớp nhịp từ đầu đến cuối, không bị trôi dần.
    """
    if not segments:
        raise ValueError("Không có đoạn video nào để ghép.")
    ffmpeg = get_ffmpeg_exe()
    width, height, fps = probe_video_stream(segments[0][0])
    width = (width or 720) // 2 * 2
    height = (height or 1280) // 2 * 2
    fps = fps if 1 <= fps <= 120 else 30.0

    cmd = [ffmpeg, "-y"]
    for path, _ in segments:
        cmd += ["-i", str(path)]
    chains = []
    for i, (_, target) in enumerate(segments):
        chains.append(
            f"[{i}:v]fps={fps:.3f},"
            f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,"
            f"tpad=stop_mode=clone:stop_duration={target:.3f},"
            f"trim=duration={target:.3f},setpts=PTS-STARTPTS[v{i}]"
        )
    labels = "".join(f"[v{i}]" for i in range(len(segments)))
    filter_complex = ";".join(chains) + f";{labels}concat=n={len(segments)}:v=1:a=0[outv]"
    cmd += [
        "-filter_complex", filter_complex, "-map", "[outv]",
        "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart", str(output_video),
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="ignore")
    if res.returncode != 0:
        raise RuntimeError(f"Lỗi ghép các đoạn video bằng ffmpeg: {res.stderr[-600:]}")
    if log:
        log(f"Đã ghép {len(segments)} đoạn thành 1 video ({width}x{height}, {fps:.0f} fps).")
    return output_video


RESOLUTION_SHORT_SIDE = {"720p": 720, "1080p": 1080, "1440p": 1440, "2160p": 2160}


def target_dimensions(width: int, height: int, target: str) -> tuple[int, int]:
    """Kích thước mới sao cho CẠNH NGẮN = độ phân giải đích (video dọc TikTok 1080p = 1080x1920).

    Không bao giờ thu nhỏ: nếu video đã đạt/vượt độ phân giải đích thì giữ nguyên kích thước.
    """
    short_target = RESOLUTION_SHORT_SIDE.get(target, 1080)
    short = min(width, height)
    if short <= 0 or short >= short_target:
        return width, height
    scale = short_target / short
    return int(round(width * scale / 2)) * 2, int(round(height * scale / 2)) * 2


def enhance_video_ffmpeg(
    input_video: Path,
    output_video: Path,
    target: str = "1080p",
    log: Optional[Callable[[str], None]] = None,
) -> Path:
    """Tăng độ nét miễn phí: khử nhiễu nhẹ → phóng to Lanczos → làm nét (chỉ kênh sáng, tránh viền màu)."""
    ffmpeg = get_ffmpeg_exe()
    width, height, _ = probe_video_stream(input_video)
    new_w, new_h = target_dimensions(width, height, target)
    filters = ["hqdn3d=1.5:1.5:6:6"]  # khử nhiễu nhẹ để không làm nét luôn cả nhiễu / vệt AI
    if (new_w, new_h) != (width, height):
        filters.append(f"scale={new_w}:{new_h}:flags=lanczos")
    filters.append("unsharp=5:5:0.8:5:5:0.0")
    cmd = [
        ffmpeg, "-y", "-i", str(input_video),
        "-map", "0:v:0", "-map", "0:a:0?",
        "-vf", ",".join(filters),
        "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p",
        "-c:a", "copy", "-movflags", "+faststart", str(output_video),
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="ignore")
    if res.returncode != 0:
        raise RuntimeError(f"Lỗi tăng độ nét bằng ffmpeg: {res.stderr[-400:]}")
    if log:
        size_note = f"{width}x{height} → {new_w}x{new_h}" if (new_w, new_h) != (width, height) else f"giữ {width}x{height}"
        log(f"Đã làm nét video bằng ffmpeg ({size_note}).")
    return output_video


def strip_audio(input_video: Path, output_video: Path, log: Optional[Callable[[str], None]] = None) -> Path:
    """Copy video stream only (used when keep_audio=False, since some engines already embed audio)."""
    ffmpeg = get_ffmpeg_exe()
    _, has_audio = probe_video_codecs(input_video)
    if not has_audio:
        shutil.copy2(input_video, output_video)
        return output_video
    cmd = [ffmpeg, "-y", "-i", str(input_video), "-map", "0:v:0", "-c:v", "copy", "-an",
           "-movflags", "+faststart", str(output_video)]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="ignore")
    if res.returncode != 0:
        raise RuntimeError(f"Lỗi bỏ âm thanh bằng ffmpeg: {res.stderr[-400:]}")
    if log:
        log("Đã bỏ track âm thanh theo lựa chọn 'không ghép nhạc gốc'.")
    return output_video


def detect_video_platform(url: str) -> str:
    lower = url.lower()
    if "youtube.com" in lower or "youtu.be" in lower:
        return "YouTube"
    if "tiktok.com" in lower or "douyin.com" in lower:
        return "TikTok"
    if "instagram.com" in lower:
        return "Instagram Reels"
    return "URL"


def download_video_from_url(
    url: str,
    target_dir: Path,
    log: Optional[Callable[[str], None]] = None,
) -> Path:
    """Download a TikTok, YouTube, YouTube Shorts, or Reels video using yt-dlp."""
    try:
        import yt_dlp
    except ImportError as exc:
        raise RuntimeError("Thiếu thư viện `yt-dlp`. Chạy `pip install yt-dlp` để tải video từ link.") from exc

    platform = detect_video_platform(url)
    target_dir.mkdir(parents=True, exist_ok=True)
    out_template = str(target_dir / "source_video.%(ext)s")
    ffmpeg_path = get_ffmpeg_exe()

    # Cap YouTube resolution to <=1080p mp4 so download is fast and clean
    fmt = (
        "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best[ext=mp4]/best"
        if platform == "YouTube"
        else "mp4/bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best"
    )

    ydl_opts = {
        "outtmpl": out_template,
        "format": fmt,
        "merge_output_format": "mp4",
        "ffmpeg_location": ffmpeg_path,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
    }
    if log:
        log(f"Đang tải video từ {platform}: {url}")

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        filename = Path(ydl.prepare_filename(info))
        mp4_candidate = filename.with_suffix(".mp4")
        final_path = mp4_candidate if mp4_candidate.exists() else filename

    if not final_path.exists():
        matches = list(target_dir.glob("source_video.*"))
        if not matches:
            raise RuntimeError(
                f"Không tải được video từ link {platform}. Hãy kiểm tra link công khai hoặc tải file .mp4 lên trực tiếp."
            )
        final_path = matches[0]

    if log:
        log(f"Đã tải xong video {platform}: {final_path.name}")
    return final_path


# Backward-compatible alias
download_tiktok_video = download_video_from_url


def normalize_image(input_path: Path, output_path: Path, max_side: int = 1536) -> Path:
    """Convert uploaded image to clean RGB JPEG and resize if excessively large."""
    with Image.open(input_path) as img:
        img = img.convert("RGB")
        w, h = img.size
        if max(w, h) > max_side:
            scale = max_side / float(max(w, h))
            img = img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
        img.save(output_path, format="JPEG", quality=94)
    return output_path


def file_to_data_uri(path: Path) -> str:
    mime, _ = mimetypes.guess_type(str(path))
    if not mime:
        mime = "application/octet-stream"
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{data}"


def create_mock_tryon_preview(person_path: Path, garment_path: Path, output_path: Path) -> Path:
    with Image.open(person_path) as person_img, Image.open(garment_path) as garment_img:
        person = person_img.convert("RGB")
        garment = garment_img.convert("RGB")
        pw, ph = person.size
        badge_w = max(160, pw // 3)
        ratio = badge_w / garment.width
        badge_h = int(garment.height * ratio)
        garment_thumb = garment.resize((badge_w, badge_h), Image.Resampling.LANCZOS)

        canvas = person.copy()
        margin = 18
        border = Image.new("RGB", (badge_w + 10, badge_h + 10), (255, 255, 255))
        x = max(margin, pw - badge_w - margin - 10)
        y = max(margin, ph - badge_h - margin - 10)
        canvas.paste(border, (x, y))
        canvas.paste(garment_thumb, (x + 5, y + 5))
        canvas.save(output_path, format="JPEG", quality=92)
    return output_path


def create_mock_dance_video(
    character_image: Path,
    driving_video: Path,
    output_video: Path,
    background_mode: str = "image_bg",
) -> Path:
    ffmpeg = get_ffmpeg_exe()
    duration = probe_video_duration(driving_video)
    if duration <= 0:
        duration = 5.0
    clip_len = min(duration, 10.0)

    bg_color = "0x00FF00" if background_mode == "green_screen" else "0x111827"
    filter_complex = (
        f"[0:v]scale=540:960:force_original_aspect_ratio=decrease,"
        f"pad=540:960:(ow-iw)/2:(oh-ih)/2:color={bg_color},setsar=1[char];"
        f"[1:v]scale=220:390:force_original_aspect_ratio=decrease,"
        f"pad=220:390:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1[ref];"
        f"[char][ref]overlay=W-w-20:20:shortest=1[outv]"
    )

    cmd = [
        ffmpeg,
        "-y",
        "-loop",
        "1",
        "-t",
        f"{clip_len:.2f}",
        "-i",
        str(character_image),
        "-t",
        f"{clip_len:.2f}",
        "-i",
        str(driving_video),
        "-filter_complex",
        filter_complex,
        "-map",
        "[outv]",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-r",
        "24",
        str(output_video),
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="ignore")
    if res.returncode != 0:
        raise RuntimeError(f"Lỗi tạo video demo bằng ffmpeg: {res.stderr[-400:]}")
    return output_video
