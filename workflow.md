Bước 1: Nhận và Trích xuất Dữ liệu (Input Processing)
Đầu vào: File video gốc tiếng Trung (.mp4 / .mkv).

Xử lý:

Dùng ffmpeg-python tách riêng luồng âm thanh gốc ra file .wav.

Dùng faster-whisper (hoặc PaddleOCR quét chữ hardsub trên hình) để bóc tách lời thoại thành văn bản kèm mốc thời gian chuẩn xác (Định dạng .srt hoặc JSON chứa start_time, end_time, text_cn).

Thực thi hiện tại: faster-whisper là bắt buộc cho ASR. Nếu bật OCR, PaddleOCR là bắt buộc; thiếu dependency thì job dừng ngay, không dùng dữ liệu giả.

Bước 2: Dịch thuật theo Ngữ cảnh (Contextual Translation)
Đầu vào: Chuỗi văn bản tiếng Trung kèm timestamp.

Dich Chinese -> Vietnamese

Đầu ra: Chuỗi lời thoại tiếng Việt chuẩn từ ngữ Hán - Việt, xưng hô theo đúng phong cách nhân vật cổ trang.

Thực thi hiện tại: dùng `deep-translator` và lớp polish thoại cổ trang cơ bản. Thiếu translator thì job dừng ngay.

Bước 3: Lồng tiếng & Đổi giọng (Hybrid TTS + RVC Engine)
Đầu vào: Kịch bản tiếng Việt.

Xử lý (Tùy chọn cấu hình):

Option 1 (Chất lượng cao): Đưa qua model Vieneu để tạo file audio nền có ngữ điệu tiếng Việt tự nhiên nhất.

Option 2 (Tốc độ cao): Đưa qua Kokoro-Vietnamese xả audio siêu tốc.

Thổi hồn địa phương: Nạp audio nền vào model RVC (Voice Conversion) local để bẻ âm sắc thành giọng miền Nam kể chuyện, giọng lão già tiên hiệp, hay giọng nhân vật đặc thù theo yêu cầu của khách.

Thực thi hiện tại: backend gọi RVC local qua command template cấu hình bằng `--rvc-command`; nếu không truyền command thì dùng wrapper `tools/rvc_webui_infer.py` cho RVC WebUI chính thức. Model mặc định nằm ở `models/rvc/<voice>.pth` hoặc thư mục hiện có `RVC/<voice>.pth`, index tương ứng `.index`. Thiếu RVC engine/model thì job dừng ngay.

Bước 4: Đồng bộ Thời gian & Lắp ráp Hậu kỳ (Time-stretching & Muxing)
Đầu vào: Các đoạn audio lồng tiếng .wav + Timestamp gốc + Video gốc.

Xử lý:

Tính toán độ dài audio mới so với khoảng thời gian của câu thoại gốc. Dùng pydub hoặc librosa co giãn thời gian nhẹ (tempo adjustment) để khớp khẩu hình (Lip-sync timing).

Thực thi hiện tại: sau RVC, từng đoạn `.wav` được stretch về đúng thời lượng `end_time - start_time` trước khi ghép vào timeline.

Dùng ffmpeg tắt/giảm âm lượng giọng nói tiếng Trung gốc về 0%, hòa trộn (mix) giọng AI tiếng Việt kèm nhạc nền kiếm hiệp/âm thanh môi trường.

Đầu ra: File Video lồng tiếng hoàn chỉnh (.mp4).
