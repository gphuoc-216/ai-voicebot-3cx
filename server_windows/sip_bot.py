import warnings
warnings.filterwarnings("ignore")
warnings.simplefilter("ignore", ResourceWarning)

import time
import subprocess
import wave
import audioop
import threading
import os
from dotenv import load_dotenv
from gtts import gTTS
from pyVoIP.VoIP import VoIPPhone, CallState
from rag_engine import answer_query
from stt_engine import transcribe_audio

load_dotenv()

os.makedirs("temp", exist_ok=True)

def text_to_speech(text: str, output_raw: str = "temp/bot_resp.raw"):
    tts = gTTS(text=text, lang="vi")
    tts.save("temp/temp_tts.mp3")
    cmd = [
        "ffmpeg", "-y", "-i", "temp/temp_tts.mp3",
        "-filter:a", "volume=0.8",
        "-ar", "8000", "-ac", "1", "-f", "u8",
        output_raw
    ]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if os.path.exists("temp/temp_tts.mp3"):
        try:
            os.remove("temp/temp_tts.mp3")
        except Exception:
            pass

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

def record_user_speech(call, output_wav="temp/user_input.wav", max_listen_sec=8):
    frames = []
    silence_count = 0
    has_spoken = False
    start_listen = time.time()
    VOICE_THRESHOLD = 300  

    try:
        for _ in range(30):
            call.read_audio(160)
    except Exception:
        pass

    while time.time() - start_listen < max_listen_sec:
        if hasattr(call, "state") and call.state == CallState.ENDED:
            return False

        try:
            data = call.read_audio(160)
        except Exception:
            break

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
                if silence_count > 30:
                    print("[+] Da nhan xong giong noi!")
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
    print("\n==================================")
    print("[+] CO CUOC GOI DEN MOI -> TIEN HANH BAT MAY (200 OK)...")
    print("==================================")
    try:
        call.answer()
        print("[+] call.answer() da gui di! Trang thai call:", call.state)
    except Exception as e:
        print(f"[-] Loi khi goi call.answer(): {e}")
        return

    print("[*] Dang cho 3CX gui ACK bat tay (1.5s)...")
    time.sleep(1.5)

    print("[*] Bat dau phat loi chao dau cuoc goi...")
    if os.path.exists("temp/greeting.raw"):
        play_audio(call, "temp/greeting.raw")
    else:
        text_to_speech("Xin chào, em là trợ lý tổng đài. Em có thể hỗ trợ gì cho mình ạ?", "temp/bot_resp.raw")
        play_audio(call, "temp/bot_resp.raw")
    print("[+] Phat loi chao hoan tat. Chuyen sang lang nghe khach hang...")

    while hasattr(call, "state") and call.state != CallState.ENDED:
        if not record_user_speech(call, "temp/user_input.wav"):
            time.sleep(0.1)
            continue

        t0 = time.time()
        user_text = transcribe_audio("temp/user_input.wav")

        if not user_text or len(user_text.strip()) < 2:
            continue

        print(f"\n[Khach hoi]: {user_text} (STT: {time.time()-t0:.2f}s)")

        t_rag = time.time()
        bot_reply = answer_query(user_text)
        print(f"[Bot dap]: {bot_reply} (RAG: {time.time()-t_rag:.2f}s)")

        text_to_speech(bot_reply, "temp/bot_resp.raw")
        play_audio(call, "temp/bot_resp.raw")

    print("[*] Cuoc goi da ket thuc.")

if __name__ == "__main__":
    print("[*] Dang khoi tao VoiceBot Extension 000 tren Windows...")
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
    print("[+] Voicebot da dang ky thanh cong. Dang cho cuoc goi...")
    try:
        while True:
            time.sleep(2)
    except KeyboardInterrupt:
        phone.stop()