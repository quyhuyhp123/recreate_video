# Hướng dẫn chạy DanceSwap AI Studio

Ứng dụng web: tải lên **ảnh nhân vật** (+ **ảnh quần áo** tùy chọn) + **video nhảy** (file, link TikTok hoặc YouTube) → AI thay nhân vật / quần áo / khuôn mặt, giữ đúng động tác nhảy và nhạc gốc.

---

## 1. Chuẩn bị

| Cần có | Ghi chú |
|---|---|
| Windows + **Python 3.12** | Kiểm tra: `python --version` |
| Internet | Để tải thư viện, video TikTok/YouTube và gọi API AI |
| ffmpeg | **Không cần cài riêng** — dùng bản đi kèm thư viện `imageio-ffmpeg` |
| API key (tùy engine) | Xem mục 4. Có thể chạy thử **không cần key** bằng chế độ Demo |

---

## 2. Cài đặt (chỉ làm 1 lần)

Mở PowerShell tại thư mục dự án (`recreate_video`):

```powershell
# 2.1 Tạo môi trường ảo (bỏ qua nếu đã có thư mục .venv)
python -m venv .venv

# 2.2 Cài thư viện chính
.\.venv\Scripts\pip.exe install -r requirements.txt

# 2.3 (Tùy chọn) Cài InsightFace cho chế độ "Chỉ Thay Mặt" chạy miễn phí trên máy
.\.venv\Scripts\pip.exe install -r requirements-faceswap.txt
```

> Bước 2.3 trên Windows cần **Microsoft C++ Build Tools**. Nếu lỗi, bạn vẫn dùng được mọi chế độ khác — chỉ engine *InsightFace Local* chưa sẵn sàng (giao diện sẽ báo "Chưa cài wheel"). Model `inswapper_128.onnx` (~554MB) tự tải về `data/models/` ở lần chạy đầu.

### 2.4 (Tùy chọn) Tạo file `.env`

```powershell
Copy-Item .env.example .env
```

Mở `.env` và điền những gì bạn có (để trống cũng chạy được — có thể nhập key trực tiếp trên giao diện):

| Biến | Dùng cho |
|---|---|
| `FAL_KEY` | FASHN, Kling, Wan 2.2 Animate (fal.ai), PixVerse Swap |
| `VIGGLE_API_KEY` | Viggle Mix / Remake |
| `HF_TOKEN` | Tăng quota miễn phí trên Hugging Face Space |
| `SELFHOST_GPU_URL` | Link server Google Colab (xem mục 6) |
| `FACEFUSION_DIR` | Thư mục chứa `facefusion.py` nếu dùng FaceFusion |
| `MAX_VIDEO_SECONDS` | Độ dài tối đa cả video (mặc định **120s**) |
| `MAX_CONCURRENT_JOBS` | Số tác vụ chạy song song (mặc định **1**, các tác vụ khác xếp hàng) |
| `HOST`, `PORT` | Địa chỉ server (mặc định `127.0.0.1:8000`) |

---

## 3. Chạy ứng dụng

```powershell
.\.venv\Scripts\python.exe run.py
```

Mở trình duyệt: **http://127.0.0.1:8000**

Dừng server: nhấn `Ctrl + C` trong cửa sổ PowerShell.

### Chạy thử nhanh không cần API key
1. Chọn chế độ bất kỳ, tải ảnh nhân vật + 1 video ngắn.
2. Nhấn nút **Chế độ Test Offline (Free)** ở góc trên → engine chuyển sang *Chế độ Demo / Test nhanh*.
3. Nhấn **Bắt đầu tạo Video AI** → nhận video ghép thử (không phải AI thật) để kiểm tra toàn bộ luồng.

---

## 4. Các bước trên giao diện

1. **Chọn chế độ** (4 thẻ trên cùng):

   | Chế độ | Ảnh nhân vật | Ảnh quần áo | Engine Bước 2 |
   |---|---|---|---|
   | Thay Nhân Vật + Quần Áo | Bắt buộc | Tùy chọn (bỏ trống = giữ đồ mặc định) | Chuyển động |
   | Chỉ Thay Mặt | Bắt buộc (ảnh rõ mặt) | Không dùng | Thay mặt |
   | Chỉ Thay Quần Áo | Tùy chọn (bỏ trống = tự lấy người từ video) | **Bắt buộc** | Chuyển động |
   | Chỉ Thay Nhân Vật | Bắt buộc | Không dùng | Chuyển động |

2. **Nguồn video**: tab *Tải file (.mp4)*, *Link TikTok* hoặc *Link YouTube*. Dùng **Bắt đầu từ (giây)** + **Độ dài tối đa** để lấy đúng đoạn muốn nhảy.
3. **Chọn cấu hình đề xuất** (khung đề xuất Trả phí / Miễn phí) hoặc tự chọn:
   - **Nền**: Nền ảnh gốc · Nền video TikTok/YT · Nền xanh.
   - **Bước 1 – Thay quần áo** và **Bước 2 – Chuyển động / Thay mặt**.
   - Engine không dùng được cho chế độ đang chọn sẽ bị **làm mờ** kèm lý do.
4. Đọc **khung cảnh báo màu vàng** (nếu có) và **ước tính chi phí**.
5. Nhấn **Bắt đầu tạo Video AI** → theo dõi tiến độ & log → **Tải video MP4**.

Lịch sử tác vụ nằm ở cuối trang (Xem / Xóa). Xóa một tác vụ đang chạy sẽ dừng nó.

### Gợi ý engine

| Mục tiêu | Trả phí (cần `FAL_KEY`) | Miễn phí |
|---|---|---|
| Thay người + đồ, **giữ nền TikTok gốc** | FASHN v1.5 + **Wan 2.2 Animate** (nền video) | CatVTON / IDM-VTON + Wan 2.2 Animate (HF Space hoặc Colab) |
| Thay người + đồ, nhảy trên **nền ảnh của bạn** | FASHN v1.5 + **Kling v2.6 Pro** (nền ảnh) | như trên, chọn nền ảnh |
| Chỉ thay mặt | PixVerse Swap | **InsightFace Local** (chạy CPU) / FaceFusion |

> Kling lấy cả nhân vật **và bối cảnh** từ ảnh tham chiếu — muốn giữ nền video gốc hãy dùng Wan 2.2 Animate.
> IDM-VTON chỉ thay phần thân trên; quần / váy liền nên dùng FASHN hoặc CatVTON.

---

## 5. Video dài (30s, 60s…)

- Cả video được xử lý tối đa `MAX_VIDEO_SECONDS` (mặc định 120s).
- Nếu video dài hơn giới hạn mỗi lần của engine, hệ thống **tự chia đều thành nhiều đoạn → thay từng đoạn → ghép lại → ghép nhạc gốc của cả bài**:

  | Engine | Giới hạn mỗi lần | Video 60s |
  |---|---|---|
  | Kling (nền ảnh) | 10s | 6 đoạn |
  | Kling (nền video / nền xanh) | 30s | 2 đoạn |
  | Wan 2.2 Animate (HF Space) | 20s | 3 đoạn |
  | Các engine còn lại | — | gửi nguyên video |

- Ô ước tính chi phí hiển thị số đoạn; mỗi đoạn tính phí tối thiểu riêng.
- Chỗ nối giữa các đoạn có thể hơi giật nhẹ.

---

## 6. Chạy miễn phí bằng Google Colab (tùy chọn)

1. Mở `colab/free_gpu_server.ipynb` trên Google Colab.
2. **Runtime → Change runtime type → GPU**. CatVTON chạy được trên T4; **Wan2.2-Animate-14B cần GPU lớn (L4 / A100)**.
3. Chạy lần lượt các cell. Cell cuối in ra link dạng `https://xxxx.trycloudflare.com`.
4. Trên web app: **Cài đặt API Key / FaceFusion / Colab** → dán link vào ô *Self-Host / Google Colab GPU URL* → **Lưu**.
5. Chọn engine *Self-Host / Google Colab GPU* ở Bước 1 và/hoặc Bước 2.

> Link Colab **thay đổi mỗi lần** chạy lại cell cuối — nhớ dán link mới vào Cài đặt.

---

## 7. Lỗi thường gặp

| Hiện tượng | Cách xử lý |
|---|---|
| `Thiếu FAL_KEY` / `Thiếu VIGGLE_API_KEY` | Nhập key trong **Cài đặt** hoặc file `.env`, hoặc chọn engine miễn phí / Demo |
| Báo lỗi 400 khi nhấn tạo video | Đọc nội dung lỗi: thường là chọn engine không hợp với chế độ, hoặc có ảnh quần áo nhưng chọn "Giữ quần áo mặc định" |
| "InsightFace Local: Chưa cài wheel" | Làm bước 2.3 |
| Không tải được link TikTok / YouTube | Video phải công khai; thử tải file `.mp4` lên trực tiếp |
| "Thời điểm bắt đầu vượt quá độ dài video" | Giảm ô **Bắt đầu từ (giây)** |
| HF Space báo lỗi / hết quota | Nhập `HF_TOKEN`, thử lại sau, hoặc dùng Colab / engine trả phí |
| Tác vụ báo "Server đã khởi động lại…" | Server bị tắt khi đang xử lý → chạy lại tác vụ |
| Tác vụ ở trạng thái `queued` lâu | Đang chờ tác vụ trước xong (tăng `MAX_CONCURRENT_JOBS` nếu máy / quota cho phép) |
| `[Errno 10048]` khi chạy `run.py` | Cổng 8000 đang bị chiếm → đổi `PORT` trong `.env` |

---

## 8. Dữ liệu & kiểm thử

- Kết quả lưu ở `data/outputs/<mã tác vụ>/`, lịch sử ở `data/jobs.json`, model ở `data/models/`.
- Chạy test (dùng thư mục tạm, không đụng vào `data/` thật):

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```
