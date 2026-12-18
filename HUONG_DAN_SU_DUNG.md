# Hướng dẫn sử dụng giao diện DanceSwap AI Studio

Tài liệu này hướng dẫn từng bước trên giao diện web để tạo ra video: **thay nhân vật, thay quần áo hoặc thay mặt** theo một video nhảy TikTok / YouTube, giữ nguyên động tác nhảy và nhạc gốc.

---

## Bố cục màn hình

Từ trên xuống dưới, giao diện gồm:

| Khu vực | Dùng để |
|---|---|
| **Thanh trên cùng** | Nút **Chế độ Test Offline (Free)** và nút **Cài đặt API Key / FaceFusion / Colab** |
| **Chọn chế độ xử lý** | 4 thẻ chế độ + khung **Đề xuất mô hình tối ưu cho chế độ này** |
| **1. Dữ liệu đầu vào** | Tải ảnh nhân vật, ảnh quần áo, video nhảy (file hoặc link) |
| **2. Tùy chỉnh Engine AI & Bối cảnh** | Chọn nền, mô hình AI, độ phân giải, đoạn video; xem ước tính chi phí; nút **Bắt đầu tạo Video AI** |
| **3. Tiến trình & Kết quả** | Thanh tiến độ, ảnh sau bước thay đồ, video kết quả, nút **Tải video MP4**, nhật ký xử lý |
| **Lịch sử video đã tạo** | Xem lại hoặc xóa các video đã làm |

---

## Quy trình chung (5 bước)

### Bước 1 — Nhập API Key (làm 1 lần)

Bỏ qua bước này nếu chỉ dùng mô hình miễn phí hoặc chế độ thử.

1. Nhấn **Cài đặt API Key / FaceFusion / Colab** ở góc trên.
2. Điền key bạn có:
   - **fal.ai API Key**: cho FASHN, Kling, Wan 2.2 Animate, PixVerse Swap.
   - **Viggle AI API Key**: cho Viggle Mix / Remake.
   - **Hugging Face Token**: tăng lượt dùng miễn phí trên Hugging Face.
   - **Self-Host / Google Colab GPU URL**: link server Colab (nếu bạn chạy notebook Colab).
3. Nhấn **Lưu cấu hình**. Key được lưu trong trình duyệt của bạn, lần sau không cần nhập lại.

> Nếu thiếu key cho mô hình đang chọn, khung cảnh báo vàng phía trên nút tạo video sẽ báo **"Cần cấu hình …"**.

### Bước 2 — Chọn chế độ

Nhấn 1 trong 4 thẻ ở khu vực **Chọn chế độ xử lý**:

| Thẻ chế độ | Kết quả | Ảnh nhân vật | Ảnh quần áo |
|---|---|---|---|
| **Thay Nhân Vật + Quần Áo** | Người trong ảnh của bạn nhảy theo video, mặc bộ đồ mới | Bắt buộc | Tùy chọn — bỏ trống thì giữ đồ đang mặc trong ảnh |
| **Chỉ Thay Mặt (Face Swap)** | Giữ nguyên người nhảy, quần áo, bối cảnh — chỉ đổi khuôn mặt | Bắt buộc (ảnh rõ mặt) | Không dùng |
| **Chỉ Thay Quần Áo trên Video** | Giữ nguyên người nhảy trong video, chỉ đổi bộ đồ | Tùy chọn — bỏ trống thì tự lấy người từ video | **Bắt buộc** |
| **Chỉ Thay Nhân Vật (Giữ đồ mặc định)** | Người trong ảnh nhảy theo video, giữ nguyên đồ đang mặc trong ảnh | Bắt buộc | Không dùng |

Khi đổi chế độ, các ô nhập và mô hình AI tự đổi theo cho phù hợp.

### Bước 3 — Tải dữ liệu đầu vào (khu vực **1. Dữ liệu đầu vào**)

1. **Ảnh nhân vật**: kéo thả ảnh vào khung 👤 hoặc nhấn vào khung để chọn file.
2. **Ảnh bộ quần áo** (nếu chế độ có dùng): kéo thả vào khung 👕.
   - Sau khi tải, ô **Loại trang phục** hiện ra: để **Tự động nhận diện**, hoặc chọn Áo / Quần–Chân váy / Váy liền–Nguyên bộ nếu AI nhận sai.
3. **Video nhảy gốc**: chọn 1 trong 3 tab:
   - **Tải file (.mp4)**: kéo thả video vào khung 🎬.
   - **Link TikTok**: dán link video TikTok (link đầy đủ hoặc `vt.tiktok.com`).
   - **Link YouTube**: dán link YouTube Shorts hoặc video YouTube thường.

Muốn bỏ một file đã chọn: nhấn dấu **✕** ở góc khung đó.

### Bước 4 — Chọn mô hình AI (khu vực **2. Tùy chỉnh Engine AI & Bối cảnh**)

**Cách nhanh nhất:** trong khung **Đề xuất mô hình tối ưu cho chế độ này**, nhấn **Chọn cấu hình này** ở dòng phù hợp. Nhãn **PAID** là trả phí, **FREE** là miễn phí. Dòng đang dùng hiện **✓ Đang chọn**.

Hoặc tự chỉnh từng mục:

| Mục | Ý nghĩa |
|---|---|
| **Chế độ bối cảnh** | **1. Giữ nền của ảnh nhân vật** · **2. Thay vào bối cảnh video gốc** (giữ nền TikTok) · **3. Nền xanh Chroma Key** (để tự ghép nền trên CapCut / Premiere) |
| **Bước 1: Mô hình Thay Quần Áo** | Mô hình mặc bộ đồ mới lên nhân vật (chỉ có tác dụng khi có ảnh quần áo) |
| **Bước 2: Mô hình Chuyển Động / Thay Mặt** | Mô hình tạo video nhảy (hoặc thay mặt). Mô hình bị **làm mờ** là không dùng được cho chế độ đang chọn |
| **Bước 3: Tăng độ nét video cuối** | Làm nét và nâng độ phân giải video sau khi AI tạo xong (xem mục [Tăng độ nét video cuối](#tăng-độ-nét-video-cuối)). Mặc định: làm nét miễn phí lên 1080p |
| **Độ phân giải** | Độ phân giải AI dùng để **tạo** video: 480p (nhanh, rẻ) · 720p (cân bằng) · 1080p |
| **Bắt đầu từ (giây)** | Lấy video từ giây thứ mấy — dùng để chọn đúng đoạn điệp khúc |
| **Độ dài tối đa (s)** | Lấy bao nhiêu giây kể từ điểm bắt đầu |
| **Prompt mô tả thêm** | Mô tả thêm bằng chữ (chỉ một số mô hình như Kling dùng; mô hình không dùng sẽ có cảnh báo) |
| **Tự động ghép lại âm thanh / nhạc gốc** | Bật: video kết quả có nhạc gốc. Tắt: video không có tiếng |

Trước khi chạy, xem 2 chỗ:
- **Ước tính chi phí** (góc trên khu vực 2), ví dụ `Ước tính: ~$1.12 (~28.560đ / 10s)`, hoặc **MIỄN PHÍ**.
- **Khung cảnh báo màu vàng** (nếu có): giải thích các lưu ý của lựa chọn hiện tại, ví dụ mô hình không giữ được nền video gốc, hoặc video sẽ được chia đoạn.

### Bước 5 — Tạo video và tải về

1. Nhấn **Bắt đầu tạo Video AI**.
2. Trang tự cuộn xuống khu vực **3. Tiến trình & Kết quả**:
   - **Thanh tiến độ** và dòng trạng thái cho biết đang làm gì.
   - Nhãn trạng thái: `QUEUED` (đang chờ lượt) → `DOWNLOADING` (chuẩn bị video) → `TRYON` (thay quần áo) → `ANIMATING` (tạo video) → `POSTPROCESSING` (tăng độ nét + ghép nhạc) → `COMPLETED` (xong) hoặc `FAILED` (lỗi).
   - Ô **Ảnh nhân vật / Sau bước thay quần áo** cho xem nhân vật đã mặc đồ mới trước khi tạo video.
   - **Nhật ký xử lý chi tiết (Logs)** ghi lại từng bước, kể cả lý do nếu bị lỗi.
3. Khi xong, video hiện ở ô **Video kết quả** → nhấn **Tải video MP4**.

Bạn có thể đóng trang trong lúc chờ: video vẫn được xử lý, mở lại trang và vào **Lịch sử video đã tạo** để xem.

---

## Công thức cho từng nhu cầu

### A. Thay người + thay quần áo, giữ nguyên nền TikTok

1. Chế độ **Thay Nhân Vật + Quần Áo**.
2. Tải **ảnh nhân vật** + **ảnh quần áo** + **video nhảy** (hoặc link TikTok).
3. Đề xuất **Trả phí giữ nền TikTok + Ánh sáng thật** (FASHN v1.5 + Wan 2.2 Animate), nền **2. Thay vào bối cảnh video gốc**.
4. **Bắt đầu tạo Video AI**.

### B. Thay người + thay quần áo, nhảy trên nền ảnh của bạn

1. Chế độ **Thay Nhân Vật + Quần Áo**.
2. Tải ảnh nhân vật + ảnh quần áo + video.
3. Đề xuất **Trả phí tốt nhất (Đề xuất)** (FASHN v1.5 + Kling v2.6 Pro), rồi chọn nền **1. Giữ nền của ảnh nhân vật**.

> Kling luôn lấy bối cảnh từ ảnh nhân vật. Nếu chọn nền video gốc với Kling, giao diện sẽ cảnh báo — muốn giữ nền TikTok hãy dùng công thức A.

### C. Thay người, giữ nguyên quần áo đang mặc trong ảnh

- Cách 1: chế độ **Thay Nhân Vật + Quần Áo** và **không tải ảnh quần áo**.
- Cách 2: chế độ **Chỉ Thay Nhân Vật (Giữ đồ mặc định)**.

Sau đó chọn đề xuất phù hợp (Kling nếu muốn nền ảnh, Wan 2.2 Animate nếu muốn nền video gốc).

### D. Chỉ đổi quần áo của người đang nhảy trong video

1. Chế độ **Chỉ Thay Quần Áo trên Video**.
2. Tải **ảnh quần áo** + video. Ảnh người có thể bỏ trống — hệ thống tự cắt một khung hình của người nhảy từ video.
3. Đề xuất **Trả phí tốt nhất (Đề xuất)** (FASHN v1.5 + Wan 2.2 Animate Replace).

### E. Chỉ thay mặt — miễn phí, chạy ngay trên máy

1. Chế độ **Chỉ Thay Mặt (Face Swap)**.
2. Tải **ảnh chân dung rõ mặt** + video.
3. Đề xuất **Miễn phí chạy ngay trên máy (Đề xuất)** (InsightFace Local).
   - Cần badge **✓ InsightFace Local: Sẵn sàng** ở khu vực chọn chế độ. Nếu badge báo *Chưa cài wheel*, chọn PixVerse Swap (trả phí) hoặc FaceFusion.
   - Lần chạy đầu tiên sẽ lâu hơn vì phải tải model về máy.

### F. Làm hoàn toàn miễn phí

Chọn các đề xuất có nhãn **FREE**:
- **Hugging Face Space**: không cần cài gì, nhưng phải xếp hàng chờ GPU, có thể hết lượt dùng, video mỗi lần tối đa 20 giây.
- **Google Colab**: cần chạy notebook Colab và dán link vào **Cài đặt → Self-Host / Google Colab GPU URL**, rồi chọn mô hình *Self-Host / Google Colab GPU*.

### G. Chạy thử nhanh, không tốn phí

Tải ảnh + video bất kỳ → nhấn **Chế độ Test Offline (Free)** ở góc trên → **Bắt đầu tạo Video AI**. Kết quả là video ghép thử (không phải AI thật), dùng để làm quen giao diện.

---

## Tăng độ nét video cuối

Nhiều mô hình AI chỉ xuất video 480p–720p. Mục **Bước 3: Tăng độ nét video cuối** (khu vực 2) làm nét và phóng to video **sau khi AI tạo xong, trước khi ghép nhạc**.

1. Ô bên trái — chọn cách tăng nét:

   | Lựa chọn | Chi phí | Khi nào dùng |
   |---|---|---|
   | **Không tăng nét** | Miễn phí | Muốn giữ nguyên video AI |
   | **Làm nét + nâng độ phân giải (ffmpeg)** — *mặc định* | Miễn phí, chạy trên máy | Dùng hằng ngày: khử nhiễu nhẹ, phóng to, làm nét. Ảnh rõ và sắc hơn nhưng không tạo thêm chi tiết mới |
   | **SeedVR2 Video Upscale (fal.ai)** | Trả phí | Muốn AI tái tạo chi tiết (tóc, vải, khuôn mặt) mà ít nhấp nháy giữa các frame |
   | **ByteDance Video Upscaler (fal.ai)** | Trả phí | Có chế độ riêng cho video do AI tạo; xuất 1080p / 2K / 4K |
   | **RealESRGAN Video Upscaler x2 (fal.ai)** | Trả phí | Phóng to đúng gấp đôi (không dùng ô độ phân giải) |

2. Ô bên phải — **độ phân giải xuất**: 720p · **1080p (khuyên dùng cho TikTok)** · 1440p (2K) · 2160p (4K).
   - Tính theo **cạnh ngắn**: video dọc TikTok 1080p = 1080×1920.
   - Video đã đạt độ phân giải này thì chỉ được làm nét, không bị thu nhỏ.

Lưu ý:
- Các lựa chọn fal.ai cần **fal.ai API Key**. Trang fal.ai không ghi giá sẵn, nên ô ước tính chi phí hiện thêm **"+ phí tăng nét (xem giá fal.ai)"** — hãy xem giá trên fal.ai trước khi chạy video dài.
- Xuất 2K / 4K cho file nặng hơn nhiều và chạy lâu hơn; với TikTok, 1080p là đủ.
- Nếu bước tăng nét bị lỗi, bạn **vẫn nhận được video** (bản chưa tăng nét). Nhật ký sẽ ghi "tăng độ nét thất bại".
- Dòng thông tin trên khu vực 3 hiện **Tăng nét: … (độ phân giải)** để biết video đã qua bước này.

---

## Video dài (30s, 60s…)

- Đặt **Bắt đầu từ (giây)** và **Độ dài tối đa (s)** để lấy đúng đoạn cần. Ví dụ video YouTube 60 giây, muốn đoạn từ giây 20 đến giây 50 → Bắt đầu từ `20`, Độ dài tối đa `30`.
- Nếu đoạn đó dài hơn mức mô hình xử lý được mỗi lần, hệ thống **tự chia thành nhiều đoạn, thay từng đoạn rồi ghép lại** và ghép nhạc của cả bài. Khung cảnh báo vàng và ô ước tính chi phí sẽ hiện số đoạn, ví dụ `… / 60s, 2 đoạn`.
- Chỗ nối giữa các đoạn có thể hơi giật nhẹ; mỗi đoạn được tính phí tối thiểu riêng.

---

## Mẹo để video đẹp

- **Ảnh nhân vật**: rõ mặt, đủ sáng, thấy rõ toàn thân, tư thế đứng thẳng, càng giống góc quay của video càng tốt.
- **Ảnh quần áo**: ảnh trải phẳng hoặc ảnh người mẫu mặc, nền đơn giản, thấy rõ toàn bộ món đồ.
- **Video nhảy**: một người nhảy, thấy rõ toàn thân, ít bị che khuất; nên thử trước với đoạn ngắn 5–10 giây rồi mới làm cả bài.
- Thử bằng **480p** trước cho nhanh và rẻ; ưng ý rồi mới chạy **720p / 1080p**.
- Để tiết kiệm: tạo video AI ở 720p rồi để **Bước 3: Tăng độ nét** nâng lên 1080p, thay vì chạy mô hình AI ở 1080p.

---

## Lịch sử video đã tạo

- Mỗi video đã làm hiện một thẻ với mã tác vụ, chế độ, mô hình và trạng thái.
- **Xem**: mở lại kết quả và nhật ký ở khu vực 3 (nếu tác vụ đang chạy, tiến độ tiếp tục cập nhật).
- **Xóa**: xóa video và các file liên quan. Xóa một tác vụ đang chạy sẽ dừng tác vụ đó.
- **Làm mới**: cập nhật lại danh sách.

---

## Thông báo thường gặp

| Thông báo | Cách xử lý |
|---|---|
| "Vui lòng chọn ảnh nhân vật / khuôn mặt trước." | Tải ảnh nhân vật (chỉ chế độ Chỉ Thay Quần Áo mới được bỏ trống) |
| "… yêu cầu chọn ảnh bộ quần áo muốn thay." | Chế độ Chỉ Thay Quần Áo bắt buộc có ảnh quần áo |
| "Bạn đã tải ảnh quần áo nhưng đang chọn 'Giữ quần áo mặc định'…" | Chọn một mô hình ở **Bước 1: Mô hình Thay Quần Áo**, hoặc nhấn ✕ để bỏ ảnh quần áo |
| "Engine … chỉ thay khuôn mặt — không dùng được cho chế độ …" | Chọn mô hình Chuyển Động, hoặc chuyển sang chế độ Chỉ Thay Mặt |
| "Cần cấu hình FAL_KEY …" (khung vàng) | Nhập key trong **Cài đặt**, hoặc chọn mô hình FREE |
| "Thời điểm bắt đầu … vượt quá độ dài video gốc" | Giảm ô **Bắt đầu từ (giây)** |
| Tác vụ đứng ở `QUEUED` | Đang chờ video trước làm xong, sẽ tự chạy |
| `FAILED` khi dùng Hugging Face | Hết lượt GPU miễn phí hoặc Space đang bận: nhập Hugging Face Token, thử lại sau, hoặc dùng mô hình khác |
| Không tải được link TikTok / YouTube | Video phải ở chế độ công khai; nếu vẫn lỗi, tải video về máy rồi dùng tab **Tải file (.mp4)** |
