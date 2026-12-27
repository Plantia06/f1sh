---
title: Hướng dẫn viên AI — Bảo tàng Chứng tích Chiến tranh
emoji: 🏛️
colorFrom: gray
colorTo: yellow
sdk: docker
app_port: 7860
pinned: false
---

# Hướng dẫn viên AI — Bảo tàng Chứng tích Chiến tranh

Web Chatbot hướng dẫn viên du lịch đa phương thức (Chữ + Nhận diện hình ảnh thực tế + Mở rộng kiến thức lịch sử/Web + Đọc thuyết minh) cho **Bảo tàng Chứng tích Chiến tranh (TP. Hồ Chí Minh)** sử dụng **Gemini API**.

## Tính năng nổi bật
- **166 mục tư liệu song ngữ Việt – Anh** và **167 ảnh trưng bày** phủ đủ 4 khu vực: Tầng G, Tầng 1, Tầng 2 và Triển lãm Hồi niệm (Requiem).
- **Nhận diện hình ảnh thực tế 2 tầng**: Đọc bảng chú thích (OCR) + nhận diện trực tiếp hiện vật/vũ khí + đối chiếu ảnh mẫu.
- **Trả lời tự nhiên, mở rộng kiến thức lịch sử & thông tin tham quan** (kèm nguồn tham khảo Wikipedia & thông tin địa chỉ, giờ mở cửa, giá vé).
- **Streaming trực tiếp từng chữ (~1 giây)** trên giao diện **Dark Minimalist** tối ưu cho cả điện thoại và máy tính.
- **Bảo mật khi chia sẻ công khai (`PUBLIC_MODE=true`)**: Ẩn nút sửa API Key và giới hạn tốc độ theo IP (`20 lượt/phút`).

## Triển khai online 24/7 miễn phí (Hugging Face Spaces — Không cần cài Git/Docker)
1. Đăng nhập [Hugging Face](https://huggingface.co/) (miễn phí, không cần thẻ).
2. Vào **Settings → Access Tokens → Create new token** (chọn quyền **Write**).
3. Chạy lệnh sau ngay trong thư mục dự án:
   ```powershell
   .\.venv\Scripts\python.exe scripts\deploy_to_hf.py
   ```
   Script sẽ tự động:
   - Tạo Space Docker công khai cho bạn,
   - Đẩy toàn bộ mã nguồn + 167 ảnh đã tối ưu (không đẩy file `.env`!),
   - Cài đặt `GEMINI_API_KEY` của bạn thành **Space Secret bảo mật** trên Hugging Face,
   - Trả về link `https://<ten-space>.hf.space` chạy **online 24/7 miễn phí**!

## Chạy cục bộ trên máy (Windows)
Nhấp đúp **`start.bat`** và mở **http://localhost:8000**.
