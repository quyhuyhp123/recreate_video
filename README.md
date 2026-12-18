# DanceSwap AI Studio

Ứng dụng web đầy đủ cho phép bạn **thay mặt (InsightFace / FaceFusion), thay quần áo, hoặc thay toàn bộ nhân vật** trên bất kỳ video nhảy nào từ **file `.mp4`, link TikTok, hoặc link YouTube / Shorts**, tự động giữ chuẩn động tác và ghép lại nhạc gốc.

## 4 Chế độ xử lý & Đề xuất mô hình tích hợp sẵn trên giao diện

1. **Thay Nhân Vật + Quần Áo (`full_swap`):**
   - *Trả phí tốt nhất:* `FASHN v1.5` + `Kling v2.6 Pro` (hoặc `Wan 2.2 Animate Replace` khi giữ nền gốc).
   - *Trả phí rẻ nhất:* `FASHN v1.5` + `Viggle Mix` (~$0.01/s).
   - *Miễn phí Open-Source:* `IDM-VTON / CatVTON` + `Wan 2.2 Animate` (Hugging Face Space / Google Colab GPU).
2. **Chỉ Thay Mặt (`face_only`) — Siêu nhẹ, chạy được ngay trên CPU:**
   - *Miễn phí chạy ngay trên máy:* **InsightFace Local (`inswapper_128.onnx`)** — tự tải model lần đầu về `data/models/`, không cần GPU rời.
   - *Miễn phí Pro:* **FaceFusion CLI Local** (`face_swapper` + làm nét `GFPGAN`), chỉ cần chỉ đường dẫn thư mục FaceFusion trong Cài đặt.
   - *Trả phí API:* **PixVerse Video Swap (`fal-ai/pixverse/swap`)**.
3. **Chỉ Thay Quần Áo trên Video (`outfit_only`) — Giữ nguyên người trong video gốc:**
   - Không cần tải ảnh nhân vật! Hệ thống tự cắt khung hình rõ nhất của người nhảy từ video → mặc bộ quần áo mới (`FASHN v1.5` / `Kling Kolors` / `CatVTON`) → áp lại vào video bằng `Wan 2.2 Animate Replace` hoặc `Kling v2.6 Pro`.
4. **Chỉ Thay Nhân Vật (`character_only`) — Giữ nguyên quần áo mặc định trên ảnh:**
   - Tự bỏ qua Bước 1 VTON, chạy thẳng `Kling v2.6/v3 Pro`, `Wan 2.2 Animate`, `Viggle Mix` hoặc Colab/HF miễn phí.

## Nguồn video đầu vào (3 tab)
- **Tải file video** (`.mp4`, `.mov`, `.webm`)
- **Link TikTok** (link thường hoặc `vt.tiktok.com`)
- **Link YouTube / YouTube Shorts** — kết hợp ô **Bắt đầu từ giây (`start_time`)** + **Độ dài tối đa (`max_duration`)** để cắt đúng đoạn điệp khúc nhảy.

---

## Cài đặt & Chạy nhanh

```powershell
# 1. Cài đặt thư viện chính
.\.venv\Scripts\pip.exe install -r requirements.txt

# 1b. (Tùy chọn) InsightFace Local cho chế độ Chỉ Thay Mặt — cần Microsoft C++ Build Tools trên Windows
.\.venv\Scripts\pip.exe install -r requirements-faceswap.txt

# 2. Khởi chạy server
.\.venv\Scripts\python.exe run.py
```

Mở trình duyệt tại: **http://127.0.0.1:8000**

### Cài thêm FaceFusion (tùy chọn nâng cao)
Ứng dụng đã tích hợp sẵn **InsightFace Local** (chỉ cần cài thêm `requirements-faceswap.txt`, model `inswapper_128.onnx` tự tải lần đầu). Nếu bạn muốn dùng thêm **FaceFusion** (có làm nét GFPGAN/CodeFormer), chỉ cần clone `https://github.com/facefusion/facefusion`, cài đặt theo hướng dẫn của họ rồi dán đường dẫn thư mục chứa `facefusion.py` vào nút **Cài đặt API Key / FaceFusion / Colab** trên giao diện.

---

## Quy tắc kết hợp Chế độ × Engine × Nền (tự kiểm tra trước khi chạy)

Backend (`app/services/rules.py`) và giao diện dùng chung một bộ quy tắc đọc từ `app/config.py`, nên tổ hợp sai bị chặn **trước khi** tải video hay tốn phí API:

| Chế độ | Engine Bước 2 được dùng | Ảnh quần áo |
|---|---|---|
| `full_swap` | Chuyển động (Kling / Wan / Viggle / HF / Colab) | Tùy chọn — có ảnh thì bắt buộc chọn mô hình thay đồ |
| `face_only` | Thay mặt (InsightFace / FaceFusion / PixVerse) | Không dùng |
| `outfit_only` | Chuyển động | Bắt buộc |
| `character_only` | Chuyển động | Không dùng |

Engine không hợp lệ vẫn hiện trong danh sách nhưng bị làm mờ. Engine Demo (`mock_motion`) dùng được cho mọi chế độ.

**Lưu ý về nền (đã đối chiếu tài liệu API chính thức):**
- **Kling Motion Control** lấy nhân vật **và bối cảnh** từ ảnh tham chiếu, giới hạn 10s (`image_bg`) / 30s (các nền khác). Muốn thay thẳng vào nền TikTok gốc → dùng **Wan 2.2 Animate Replace**.
- **Wan 2.2 Animate (fal.ai)** không có tham số prompt; nền xanh sẽ chạy chế độ Move (nền theo ảnh nhân vật).
- **Wan 2.2 Animate (HF Space)** mặc định dùng Space công khai `alexnasa/Wan2.2-Animate-ZEROGPU` (tối đa 20s) vì Space chính thức `Wan-AI/Wan2.2-Animate` không còn công khai — có thể đổi trong Cài đặt.
- **IDM-VTON (HF Space)** chỉ tự tạo mask thân trên; quần / váy liền nên dùng FASHN hoặc CatVTON.

## Video dài hơn giới hạn của engine → tự chia đoạn & ghép lại

Video (file hoặc link TikTok / YouTube) được xử lý tối đa `MAX_VIDEO_SECONDS` (mặc định **120s**). Nếu dài hơn giới hạn mỗi lần của engine, hệ thống tự động:

1. Chia đều video thành ít đoạn nhất có thể (60s với giới hạn 30s → 2×30s; 65s → 3×21.7s — không có đoạn cuối quá ngắn).
2. Thay từng đoạn bằng **cùng một ảnh nhân vật** (bước thay quần áo chỉ chạy 1 lần cho cả video).
3. Ghép các đoạn lại, ép mỗi đoạn đúng thời lượng gốc và cùng kích thước / fps.
4. Ghép nhạc gốc của **cả video** ở Bước 3, nên nhạc không lệch nhịp.

| Engine | Giới hạn mỗi lần | Video 60s |
|---|---|---|
| Kling v2.6 / v3 | 10s (nền ảnh) · 30s (nền khác) | 6 đoạn · 2 đoạn |
| Wan 2.2 Animate (HF Space) | 20s | 3 đoạn |
| Demo (Mock) | 10s | 6 đoạn |
| Wan fal / Viggle / PixVerse / Colab / InsightFace / FaceFusion | chưa đặt giới hạn | gửi nguyên video |

Lưu ý: chỗ nối giữa các đoạn có thể hơi giật nhẹ; mỗi đoạn bị tính phí tối thiểu riêng (ước tính chi phí trên giao diện đã tính theo số đoạn). Nếu một đoạn lỗi, job dừng và báo đã xong bao nhiêu đoạn.

## Tăng độ nét video cuối (Bước 3, tùy chọn)

Chạy sau khi AI tạo video (và sau khi ghép các đoạn), trước khi ghép nhạc gốc. Lỗi ở bước này không làm hỏng job — video AI chưa tăng nét vẫn được xuất.

| Lựa chọn | Cách làm |
|---|---|
| `none` | Giữ nguyên video AI |
| `ffmpeg_sharpen` (**mặc định**, miễn phí) | `hqdn3d` khử nhiễu nhẹ → `scale` Lanczos tới độ phân giải đích → `unsharp` làm nét kênh sáng |
| `fal_seedvr` | `fal-ai/seedvr/upscale/video` (`upscale_mode=target`, `target_resolution`) |
| `fal_bytedance_upscaler` | `fal-ai/bytedance-upscaler/upscale/video` (`enhancement_preset=aigc`, giữ nguyên fps) |
| `fal_realesrgan` | `fal-ai/video-upscaler` (`scale=2`) |

Độ phân giải xuất (`720p` / `1080p` / `1440p` / `2160p`) tính theo cạnh ngắn và không bao giờ thu nhỏ video. Tham số fal.ai đã đối chiếu trang API chính thức; fal.ai không công bố giá trên trang model nên giao diện ghi "xem giá fal.ai".

## Xử lý tác vụ
- Các job được xếp hàng thật (`MAX_CONCURRENT_JOBS`, mặc định 1) — job chờ hiển thị trạng thái `queued`.
- `data/jobs.json` được ghi nguyên tử, an toàn khi nhiều job chạy song song. Nếu server khởi động lại khi job đang chạy, job đó được đánh dấu thất bại thay vì treo mãi.
- Xóa một job đang chạy sẽ dừng job đó ở bước kế tiếp và không để nó xuất hiện lại trong lịch sử.
- Chỉ thư mục `data/outputs` được phục vụ qua `/files/outputs/...`.
- Video đầu vào `.mov` / `.webm` / HEVC được tự chuẩn hóa sang H.264 MP4.

## Google Colab (`colab/free_gpu_server.ipynb`)
- Bước 2 chạy đúng quy trình chính thức của **Wan2.2-Animate-14B**: tiền xử lý (`preprocess_data.py`) → `generate.py` (Replace + Relighting LoRA khi chọn nền video gốc).
- Bước 1 dùng **CatVTON** lấy mã nguồn từ Hugging Face Space `zhengchong/CatVTON` (repo GitHub cũ không còn).
- Server Colab dùng hàng đợi job bất đồng bộ (`POST` → `job_id` → poll → tải kết quả) để render lâu không bị tunnel cắt kết nối. App vẫn tương thích với server kiểu cũ trả thẳng file.
- Wan 14B cần GPU lớn (L4/A100); T4 miễn phí phù hợp cho CatVTON.

## Chạy test
```powershell
.\.venv\Scripts\python.exe -m pytest -q
```
Test dùng thư mục dữ liệu tạm (`DANCESWAP_DATA_DIR`), không ghi vào `data/` thật của bạn.
