import os
import subprocess
import datetime

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Thư mục lưu trữ bản backup và mật khẩu mã hóa
BACKUP_DIR = "/root/3cx_backups"
TIMESTAMP = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
RAW_TAR = f"{BACKUP_DIR}/3cx_raw_{TIMESTAMP}.tar.gz"
ENC_FILE = f"{BACKUP_DIR}/3cx_backup_{TIMESTAMP}.tar.gz.enc"

# Đặt mật khẩu bí mật dùng để mã hóa file bằng AES-256 (đọc từ biến môi trường)
SECRET_KEY = os.environ.get("BACKUP_SECRET_KEY", "")
if not SECRET_KEY:
    raise RuntimeError("Thiếu biến môi trường BACKUP_SECRET_KEY.")

os.makedirs(BACKUP_DIR, exist_ok=True)

print(f"[*] --- BẮT ĐẦU QUY TRÌNH BACKUP DỮ LIỆU ({TIMESTAMP}) ---")

# 1. Trích xuất cơ sở dữ liệu PostgreSQL của 3CX
print("[*] Đang xuất cơ sở dữ liệu PostgreSQL (database_single)...")
dump_cmd = "su - postgres -c 'pg_dump -d database_single' > /tmp/3cx_db.sql"
subprocess.run(dump_cmd, shell=True, check=True)

# 2. Đóng gói database, cấu hình máy chủ VÀ DỮ LIỆU ÂM THANH
print("[*] Đang đóng gói tệp tin cấu hình và file ghi âm/voicemail...")
# Đã bổ sung đường dẫn /Recordings/ và /Voicemail/ vào lệnh tar
tar_cmd = f"tar -czf {RAW_TAR} /tmp/3cx_db.sql /var/lib/3cxpbx/Instance1/Data/Http/ /var/lib/3cxpbx/Instance1/Data/Recordings/ /var/lib/3cxpbx/Instance1/Data/Ivr/Voicemail/ 2>/dev/null"
subprocess.run(tar_cmd, shell=True)
os.remove("/tmp/3cx_db.sql")

# 3. Mã hóa file nén bằng chuẩn AES-256-CBC với PBKDF2
print("[*] Đang mã hóa file sao lưu bằng thuật toán AES-256-CBC...")
encrypt_cmd = f"openssl enc -aes-256-cbc -salt -pbkdf2 -in {RAW_TAR} -out {ENC_FILE} -k '{SECRET_KEY}'"
subprocess.run(encrypt_cmd, shell=True, check=True)
os.remove(RAW_TAR)  # Xóa bỏ file gốc chưa mã hóa để bảo mật tuyệt đối

print(f"[+] SAO LƯU THÀNH CÔNG: {ENC_FILE}")

# 4a. Tự động đẩy file mã hóa lên Google Drive (Offsite Storage)
print("[*] Đang đẩy bản sao lưu lên Google Drive...")
subprocess.run(f"rclone copy {ENC_FILE} gdrive:3cx_backups/", shell=True, check=True)
print("[+] Đã đồng bộ thành công lên Google Drive!")

# 5. Tự động xóa các bản sao lưu cũ hơn 7 ngày để tránh đầy ổ cứng
clean_cmd = f"find {BACKUP_DIR} -name '*.enc' -mtime +7 -delete"
subprocess.run(clean_cmd, shell=True)
print("[+] Dọn dẹp bản sao lưu cũ hoàn tất.")
