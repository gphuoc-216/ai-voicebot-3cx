# AI Voicebot 3CX — Hệ thống Tổng đài Chăm sóc Khách hàng Tự động

Hệ thống **AI Voicebot** tích hợp trực tiếp với tổng đài doanh nghiệp **3CX Phone System** qua giao thức SIP/RTP, hỗ trợ nhận dạng giọng nói tiếng Việt thời gian thực trên GPU, truy xuất tri thức **RAG (ChromaDB)**, sinh phản hồi tự nhiên bằng **Google Gemini API**, cân bằng tải **Horizontal Scaling** qua Nginx và sao lưu tổng đài mã hóa **AES-256**.

---

## Kiến trúc hệ thống

```mermaid
flowchart LR
    Customer["Khách hàng gọi điện"] -->|SIP / RTP 8kHz| PBX["3CX PBX Server (Debian)"]
    PBX -->|Extension 000| Bot["SIP Bot Client (pyVoIP + VAD + gTTS)"]
    Bot -->|HTTP POST + call_id + X-API-Key| Nginx["Nginx Load Balancer (:8080)<br/>least_conn + Rate Limit"]
    Nginx --> W1["AI Worker 1 (:8001)"]
    Nginx --> W2["AI Worker 2 (:8002)"]
    W1 & W2 --> STT["Faster-Whisper (CUDA GTX 1650)"]
    W1 & W2 --> RAG["ChromaDB + Vietnamese Utils"]
    RAG --> LLM["Google Gemini API"]
```

### Luồng xử lý cuộc gọi
1. **Tiếp nhận thoại (Debian):** `sip_bot_client.py` đăng ký Extension vào 3CX, tự động bắt máy (`200 OK`), phát lời chào và dùng thuật toán **VAD (RMS threshold)** để cắt câu nói của khách hàng. Mỗi cuộc gọi được gắn một `call_id` (`UUID`) riêng để tránh xung đột tệp âm thanh khi có nhiều cuộc gọi đồng thời.
2. **Cân bằng tải & Bảo mật (Nginx):** Request âm thanh kèm header `X-API-Key` đi qua Nginx Reverse Proxy (`config/nginx.conf`), áp dụng `least_conn` và giới hạn tần suất (`limit_req`) để phân phối sang các AI Worker.
3. **Nhận dạng giọng nói (STT):** `stt_engine.py` upsample âm thanh viễn thông `8kHz` lên `16kHz`, chạy `faster-whisper` trên GPU (có **GPU Warm-up** khi khởi động để loại bỏ độ trễ cuộc gọi đầu) và chuẩn hóa thuật ngữ tiếng Việt qua `vietnamese_utils.py`.
4. **RAG & Sinh phản hồi (LLM):** `rag_engine.py` truy vấn ngữ cảnh từ `knowledge_base.txt` qua **ChromaDB**, lọc ảo giác (hallucination) và gọi **Gemini API** (có cơ chế fallback đa model khi gặp lỗi quota `429`).
5. **Phản hồi giọng nói (TTS):** Văn bản phản hồi được chuyển thành âm thanh (`gTTS`), nén về chuẩn viễn thông `8000Hz 8-bit mono` bằng `ffmpeg` và phát trực tiếp theo từng gói RTP 20ms.

---

## Cấu trúc thư mục

```text
ai_voicebot/
├── client_debian/
│   ├── sip_bot_client.py      # SIP/RTP Client kết nối 3CX, VAD, TTS và gọi AI API
│   └── secure_backup.py       # Sao lưu 3CX (PostgreSQL + Recordings + Voicemail) mã hóa AES-256 & đẩy Google Drive
├── config/
│   └── nginx.conf             # Cấu hình Nginx Load Balancer (least_conn, rate limit)
├── server_windows/
│   ├── ai_server.py           # FastAPI Server xử lý audio theo call_id & xác thực X-API-Key
│   ├── stt_engine.py          # Faster-Whisper chạy trên NVIDIA CUDA GPU
│   ├── rag_engine.py          # ChromaDB Vector Search + Google Gemini API
│   ├── vietnamese_utils.py    # Chuẩn hóa chính tả/từ khóa tiếng Việt cho STT
│   ├── sip_bot.py             # Phiên bản chạy trực tiếp trên Windows
│   └── knowledge_base.txt     # Cơ sở tri thức sản phẩm & chính sách cửa hàng
├── .env.example               # Mẫu biến môi trường (API Key, SIP, Backup Secret)
├── .gitignore
└── requirements.txt
```

---

## Công nghệ sử dụng

- **Tổng đài & VoIP:** 3CX Phone System, `pyVoIP` (SIP/RTP), `ffmpeg`
- **Speech-to-Text (STT):** `faster-whisper` (`int8_float16` trên NVIDIA CUDA 12)
- **RAG & LLM:** `ChromaDB`, `google-genai` (Gemini), `vietnamese_utils` (Regex/Hotwords)
- **Text-to-Speech (TTS):** `gTTS`
- **Backend & Scaling:** `FastAPI`, `Uvicorn`, `Nginx` (`least_conn`, `limit_req`)
- **An ninh & Sao lưu:** `X-API-Key` Auth, `OpenSSL AES-256-CBC (PBKDF2)`, `pg_dump`, `rclone`

---

## Hướng dẫn cài đặt & Vận hành

### 1. Cấu hình biến môi trường
Sao chép file `.env.example` thành `.env` và điền các thông tin cấu hình của bạn:
```bash
cp .env.example .env
```

### 2. Chạy AI Server (Windows GPU)
```powershell
cd server_windows
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r ..\requirements.txt

# Khởi chạy Worker (ví dụ 2 worker cho Nginx Load Balancer)
uvicorn ai_server:app --host 0.0.0.0 --port 8001
uvicorn ai_server:app --host 0.0.0.0 --port 8002
```

### 3. Chạy SIP Bot Client & Nginx (Debian 3CX)
- Cài đặt các gói hệ thống: `ffmpeg`, `nginx`, `rclone`, `openssl`.
- Áp dụng cấu hình cân bằng tải từ `config/nginx.conf` vào `/etc/nginx/sites-available/default` và khởi động lại Nginx.
- Chạy SIP Bot Client:
```bash
python3 client_debian/sip_bot_client.py
```

### 4. Sao lưu dữ liệu tổng đài tự động
Script `client_debian/secure_backup.py` tự động xuất PostgreSQL `database_single`, đóng gói cấu hình Web, file ghi âm cuộc gọi (`Recordings`) và hộp thư thoại (`Voicemail`), mã hóa `AES-256-CBC`, đẩy lên Google Drive và tự xóa bản sao lưu cũ hơn 7 ngày.
