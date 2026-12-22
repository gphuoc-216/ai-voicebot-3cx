import os
import time
import shutil
import wave
import numpy as np
# --- Đã thêm thư viện Form để nhận call_id từ Debian ---
from fastapi import FastAPI, UploadFile, File, Depends, HTTPException, Security, Form
from fastapi.security.api_key import APIKeyHeader
from starlette.status import HTTP_403_FORBIDDEN
from dotenv import load_dotenv
import uvicorn

load_dotenv()

from stt_engine import transcribe_audio, model as whisper_model
from rag_engine import answer_query

app = FastAPI(title="AI Voice Engine Server")
os.makedirs("temp_server", exist_ok=True)

# --- KHỞI TẠO BẢO MẬT API KEY ---
API_KEY_SECRET = os.environ.get("API_KEY_SECRET", "")
if not API_KEY_SECRET:
    raise RuntimeError("Thieu bien moi truong API_KEY_SECRET. Vui long cau hinh trong file .env.")
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

async def verify_api_key(api_key: str = Security(api_key_header)):
    if api_key != API_KEY_SECRET:
        raise HTTPException(
            status_code=HTTP_403_FORBIDDEN, detail="Truy cap bi tu choi! Sai API Key."
        )
    return api_key
# --------------------------------

# Warm-up GPU ngay khi server khởi động để loại bỏ độ trễ 13s của cuộc gọi đầu
@app.on_event("startup")
def warmup_gpu():
    print("[*] Dang khoi dong nong GPU (Warm-up CUDA)...")
    try:
        dummy_audio = np.zeros(16000, dtype=np.float32)
        whisper_model.transcribe(dummy_audio, language="vi")
        print("[+] Warm-up GPU hoan tat! San sang phuc vu voi do tre thap nhat.")
    except Exception as e:
        print(f"[-] Warm-up gap loi nho: {e}")

@app.get("/")
def root():
    return {"status": "running", "engine": "GTX 1650 + ChromaDB + Gemini"}

# --- BỔ SUNG call_id VÀO REQUEST ĐỂ THEO DÕI LOG CHÍNH XÁC ---
@app.post("/process_audio")
async def process_audio(
    file: UploadFile = File(...), 
    call_id: str = Form("default_call"), 
    api_key: str = Depends(verify_api_key)
):
    t_start = time.perf_counter()
    # Tên file tạm giờ chứa luôn cả call_id để truy vết dễ dàng
    temp_path = os.path.join("temp_server", f"input_{call_id[:8]}_{int(time.time()*1000)}.wav")
    
    with open(temp_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    # 1. STT trên GPU
    t0 = time.perf_counter()
    user_text = transcribe_audio(temp_path)
    t_stt = time.perf_counter() - t0

    if os.path.exists(temp_path):
        try: os.remove(temp_path)
        except Exception: pass

    if not user_text:
        return {"user_text": "", "bot_reply": "", "status": "no_speech"}

    # Thêm mã ID vào dòng Print để biết cuộc gọi nào đang nói
    print(f"\n[{call_id[:8]}] [Khách nói]: {user_text} (STT GPU: {t_stt:.2f}s)")

    # 2. RAG + Gemini 
    t1 = time.perf_counter()
    bot_reply = answer_query(user_text)
    t_rag = time.perf_counter() - t1

    t_total = time.perf_counter() - t_start
    print(f"[{call_id[:8]}] [Bot trả lời]: {bot_reply} (RAG+LLM: {t_rag:.2f}s)")
    print(f"[{call_id[:8]}] [Tổng độ trễ]: {t_total:.2f}s\n")

    # --- BẮT ĐẦU ĐOẠN CODE LƯU LOG THỰC TẾ ---
    try:
        import datetime
        current_time = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open("chat_history_real.txt", "a", encoding="utf-8") as log_file:
            log_file.write(f"[{current_time}] (Call ID: {call_id[:8]})\n")
            log_file.write(f"[Khách hỏi]: {user_text}\n")
            log_file.write(f"[Bot đáp]: {bot_reply}\n")
            log_file.write("-" * 50 + "\n")
    except Exception as e:
        print(f"[-] Loi ghi log hoi thoai: {e}")
    # --- KẾT THÚC ĐOẠN CODE LƯU LOG ---

    return {
        "user_text": user_text,
        "bot_reply": bot_reply,
        "stt_time": t_stt,
        "rag_time": t_rag,
        "status": "success"
    }

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)