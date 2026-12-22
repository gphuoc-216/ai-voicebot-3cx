import warnings
warnings.filterwarnings("ignore")

import time
import subprocess
import wave
import audioop
import os
import requests
import uuid  # <-- Thêm thư viện để tạo mã cuộc gọi riêng biệt
from gtts import gTTS
from pyVoIP.VoIP import VoIPPhone, CallState

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

os.makedirs("temp", exist_ok=True)

# Trỏ vào Nginx Load Balancer (mặc định localhost:8080)
WINDOWS_AI_URL = os.environ.get("WINDOWS_AI_URL", "http://127.0.0.1:8080/process_audio")
# Khai báo chìa khóa bảo mật khớp với máy Windows (đọc từ biến môi trường)
API_KEY_SECRET = os.environ.get("API_KEY_SECRET", "")

# Thêm tham số output_mp3 để mỗi cuộc gọi có file riêng, chống ghi đè
def text_to_speech(text: str, output_raw: str, output_mp3: str):
    tts = gTTS(text=text, lang="vi")
    tts.save(output_mp3)
    cmd = [
        "ffmpeg", "-y", "-i", output_mp3,
        "-filter:a", "volume=0.8",
        "-ar", "8000", "-ac", "1", "-f", "u8",
        output_raw
    ]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if os.path.exists(output_mp3):
        try: os.remove(output_mp3)
        except Exception: pass

def play_audio(call, raw_path: str):
    try:
        with open(raw_path, "rb") as f:
            audio_bytes = f.read()

        chunk_size = 160
        total_chunks = len(audio_bytes) // chunk_size
        pre_buffer = min(3, total_chunks)
        
        for i in range(pre_buffer):
            call.write_audio(audio_bytes[i * chunk_size : (i + 1) * chunk_size])

        start_time = time.perf_counter()
        for i in range(pre_buffer, total_chunks):
            if hasattr(call, "state") and call.state == CallState.ENDED:
                break
            call.write_audio(audio_bytes[i * chunk_size : (i + 1) * chunk_size])
            target_time = start_time + ((i - pre_buffer + 1) * 0.020)
            diff = target_time - time.perf_counter()
            if diff > 0:
                time.sleep(diff)
    except Exception as e:
        print(f"[-] Loi play_audio: {e}")

def record_user_speech(call, output_wav, max_listen_sec=8):
    frames = []
    silence_count = 0
    has_spoken = False
    start_listen = time.time()
    VOICE_THRESHOLD = 300  

    try:
        for _ in range(20): call.read_audio(160)
    except Exception: pass

    while time.time() - start_listen < max_listen_sec:
        if hasattr(call, "state") and call.state == CallState.ENDED:
            return False

        try: data = call.read_audio(160)
        except Exception: break

        if not data or len(data) < 160:
            time.sleep(0.01)
            continue

        pcm16 = audioop.bias(data, 1, -128)
        pcm16 = audioop.lin2lin(pcm16, 1, 2)
        rms = audioop.rms(pcm16, 2)

        if rms > VOICE_THRESHOLD:
            if not has_spoken:
                print(f"[*] Bat dau nhan giong noi (RMS: {rms})...")
            has_spoken = True
            silence_count = 0
            frames.append(pcm16)
            start_listen = time.time() 
            max_listen_sec = 15 
        else:
            if has_spoken:
                frames.append(pcm16)
                silence_count += 1
                if silence_count > 25: 
                    print("[+] Nhan xong giong noi!")
                    break

    if not has_spoken or len(frames) < 15:
        return False

    with wave.open(output_wav, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(8000)
        wf.writeframes(b"".join(frames))

    return True

def handle_incoming_call(call):
    # --- MỞ RỘNG HÀNG NGANG: TẠO ID RIÊNG CHO MỖI CUỘC GỌI ---
    call_id = str(uuid.uuid4())
    bot_raw = f"temp/bot_resp_{call_id}.raw"
    temp_mp3 = f"temp/temp_tts_{call_id}.mp3"
    user_wav = f"temp/user_input_{call_id}.wav"
    
    print("\n==================================")
    print(f"[+] CO CUOC GOI DEN MOI -> BAT MAY (ID: {call_id[:8]})")
    print("==================================")
    try: 
        call.answer()
    except Exception as e:
        print(f"[-] Loi call.answer(): {e}")
        return

    time.sleep(0.5)
    print("[*] Phat loi chao...")
    text_to_speech("Xin chào, em là trợ lý tổng đài. Em có thể hỗ trợ gì cho mình ạ?", bot_raw, temp_mp3)
    play_audio(call, bot_raw)
    print("[+] Dang lang nghe khach hang...")

    while hasattr(call, "state") and call.state != CallState.ENDED:
        if not record_user_speech(call, user_wav):
            time.sleep(0.1)
            continue

        try:
            print(f"[*] Dang gui audio sang Windows de xu ly...")
            headers = {
                "X-API-Key": API_KEY_SECRET
            }
            
            with open(user_wav, "rb") as f:
                # Đính kèm thêm data call_id để server Windows biết file của cuộc gọi nào
                res = requests.post(WINDOWS_AI_URL, files={"file": f}, data={"call_id": call_id}, headers=headers, timeout=15)
            
            # Xóa file thu âm cục bộ ngay sau khi gửi để tránh đầy ổ cứng
            if os.path.exists(user_wav):
                try: os.remove(user_wav)
                except Exception: pass
                
            if res.status_code == 200:
                data = res.json()
                bot_reply = data.get("bot_reply", "")
                if bot_reply:
                    text_to_speech(bot_reply, bot_raw, temp_mp3)
                    play_audio(call, bot_raw)
            else:
                print(f"[-] Windows Server tra ve loi: {res.status_code} - Sai API Key hoac bi chan!")
        except Exception as e:
            print(f"[-] Loi goi API sang Windows: {e}")

    print(f"[*] Cuoc goi (ID: {call_id[:8]}) da ket thuc.")
    
    # Dọn dẹp nốt file raw khi cúp máy
    if os.path.exists(bot_raw):
        try: os.remove(bot_raw)
        except Exception: pass

if __name__ == "__main__":
    print("[*] Khoi dong SIP Bot Client tren Debian (Localhost 127.0.0.1)...")
    phone = VoIPPhone(
        server=os.environ.get("SIP_SERVER", "127.0.0.1"),
        port=int(os.environ.get("SIP_PORT", "5060")),
        username=os.environ.get("SIP_USERNAME", "000"),
        password=os.environ.get("SIP_PASSWORD", ""),
        myIP=os.environ.get("SIP_MY_IP", "127.0.0.1"),
        sipPort=5070,
        callCallback=handle_incoming_call
    )
    phone.start()
    print("[+] Extension 000 da san sang tren Debian. Dang cho cuoc goi...")
    try:
        while True: time.sleep(2)
    except KeyboardInterrupt:
        phone.stop()
