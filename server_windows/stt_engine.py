import os
import sys
import wave
import numpy as np

# Tự động nạp thư mục chứa cublas64_12.dll và cudnn trong venv trên Windows
venv_site = os.path.join(sys.prefix, "Lib", "site-packages", "nvidia")
for sub in ("cublas", "cudnn"):
    bin_dir = os.path.join(venv_site, sub, "bin")
    if os.path.isdir(bin_dir):
        os.add_dll_directory(bin_dir)
        os.environ["PATH"] = bin_dir + os.pathsep + os.environ.get("PATH", "")




from faster_whisper import WhisperModel
import warnings
from vietnamese_utils import fix_transcript, is_noise_or_hallucination, WHISPER_KWARGS

warnings.filterwarnings("ignore")

# Khởi tạo Whisper Model 'small' tối ưu GPU GTX 1650
MODEL_SIZE = "small"
print(f"[*] Dang khoi tao WhisperModel ({MODEL_SIZE})...")

try:
    model = WhisperModel(MODEL_SIZE, device="cuda", compute_type="int8_float16")
    print(f"[+] STT dang chay tren GPU GTX 1650 ({MODEL_SIZE} - int8_float16)!")
except Exception as e:
    print(f"[-] GPU khoi tao that bai ({e}), chuyen sang CPU int8...")
    model = WhisperModel(MODEL_SIZE, device="cpu", compute_type="int8")

def read_wav_to_numpy(audio_path: str):
    with wave.open(audio_path, "rb") as wf:
        n_channels = wf.getnchannels()
        framerate = wf.getframerate()
        frames = wf.readframes(wf.getnframes())

    audio = np.frombuffer(frames, dtype=np.int16)
    if n_channels > 1:
        audio = audio[::n_channels]

    # Loại bỏ các đoạn âm thanh im lặng hoặc nhiễu nền
    rms = np.sqrt(np.mean(audio.astype(np.float32)**2))
    if rms < 150:
        return None

    audio_float = audio.astype(np.float32) / 32768.0

    # Resample từ chuẩn SIP 8000Hz lên 16000Hz
    if framerate == 8000:
        audio_float = np.repeat(audio_float, 2)
    return audio_float

def transcribe_audio(audio_path: str) -> str:
    if not os.path.exists(audio_path) or os.path.getsize(audio_path) < 2000:
        return ""
    try:
        audio_data = read_wav_to_numpy(audio_path)
        if audio_data is None or len(audio_data) < 8000:
            return ""

        # Gọi mô hình STT với các tham số giảm ảo giác từ vietnamese_utils
        segments, info = model.transcribe(audio_data, **WHISPER_KWARGS)
        raw_text = " ".join([seg.text for seg in segments]).strip()

        # Kiểm tra xem âm thanh có phải là nhiễu / tiếng thở / tiếng ù không
        if is_noise_or_hallucination(raw_text):
            print(f"[*] Bo qua am thanh nhieu / ao giac: '{raw_text}'")
            return ""

        # Sửa lỗi chính tả tự động (ví dụ: 'ớt bộ' -> 'Oppo', 'xeo mươi' -> 'Xiaomi')
        final_text = fix_transcript(raw_text)
        return final_text
    except Exception as e:
        print(f"[-] Loi STT: {e}")
        return ""