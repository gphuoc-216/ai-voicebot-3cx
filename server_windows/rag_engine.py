import os
import chromadb
from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()

# 1. Khởi tạo Gemini Client
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "")
if not GEMINI_KEY:
    raise RuntimeError("Thieu bien moi truong GEMINI_API_KEY. Vui long cau hinh trong file .env.")
client = genai.Client(api_key=GEMINI_KEY)

# 2. Khởi tạo ChromaDB (Giữ nguyên collection giữa 2 worker 8001 & 8002, không xóa khi khởi động)
CHROMA_PATH = "chroma_db"
chroma_client = chromadb.PersistentClient(path=CHROMA_PATH)
collection = chroma_client.get_or_create_collection(name="phone_store_kb")

# 3. Hàm tự động đọc file text bên ngoài và nạp vào ChromaDB
def load_knowledge_from_file(file_path: str = "knowledge_base.txt"):
    global collection
    if not os.path.exists(file_path):
        print(f"[-] Khong tim thay file {file_path}")
        return

    with open(file_path, "r", encoding="utf-8") as f:
        content = f.read()

    # Tách đoạn văn bản theo các dòng trống (mỗi đoạn là 1 mẩu tri thức)
    raw_chunks = content.split("\n\n")
    chunks = [c.strip() for c in raw_chunks if len(c.strip()) > 10]

    ids = [f"chunk_{i}" for i in range(len(chunks))]
    if chunks:
        collection = chroma_client.get_or_create_collection(name="phone_store_kb")
        collection.upsert(ids=ids, documents=chunks)
        print(f"[+] Da doc va nap thanh cong {len(chunks)} doan tri thuc tu file '{file_path}' vao ChromaDB!")

# Nạp dữ liệu từ file text khi khởi động
load_knowledge_from_file("knowledge_base.txt")

# 4. Quản lý lịch sử hội thoại
conversation_history = []
MAX_TURNS = 6

def reset_conversation():
    global conversation_history
    conversation_history = []

HALLUCINATIONS = [
    "subscribe", "đăng ký", "ghiền mì gõ", "ghien mi go",
    "la la school", "lalaschool", "cảm ơn đã theo dõi", 
    "hãy like", "chia sẻ", "video", "kênh", "tạm biệt các bạn"
]

def search_rag_context(query: str, n_results: int = 2) -> str:
    global collection
    try:
        # Làm mới tham chiếu collection để tránh lỗi lệch ID giữa 2 tiến trình
        collection = chroma_client.get_or_create_collection(name="phone_store_kb")
        results = collection.query(query_texts=[query], n_results=n_results)
        docs = results.get("documents", [[]])[0]
        distances = results.get("distances", [[]])[0]
        
        valid_docs = []
        for doc, dist in zip(docs, distances):
            if dist <= 1.48:
                valid_docs.append(doc)

        if valid_docs:
            return "\n".join(valid_docs)
    except Exception as e:
        print(f"[-] Loi truy van ChromaDB: {e}")
    return ""

def answer_query(query: str) -> str:
    global conversation_history
    if not query or len(query.strip()) < 2:
        return ""

    q_lower = query.lower()
    q_clean = q_lower.replace(" ", "")
    
    # Lọc nhiễu / Ảo giác
    if any(h.replace(" ", "") in q_clean for h in HALLUCINATIONS) and len(query.split()) < 15:
        print(f"[*] Bo qua hallucination: '{query}'")
        return ""

    # Xã giao kết thúc
    bye_keywords = ["tạm biệt", "tam biet", "hẹn gặp lại", "kết thúc", "cảm ơn nhé", "cam on nha", "cảm ơn em", "thôi cảm ơn", "ok cảm ơn"]
    if any(k in q_lower for k in bye_keywords):
        reset_conversation()
        return "Dạ cửa hàng cảm ơn anh chị rất nhiều, chúc anh chị một ngày thật nhiều niềm vui ạ!"

    context = search_rag_context(query, n_results=2)
    if context:
        print(f"[*] Context RAG khop:\n{context}")

    history_text = ""
    if conversation_history:
        history_text = "\n".join([f"{role}: {msg}" for role, msg in conversation_history])

    system_instruction = f"""Bạn là nhân viên tổng đài chăm sóc khách hàng thân thiện và chuyên nghiệp của cửa hàng 'Thế Giới Công Nghệ'.
Nhiệm vụ:
- Dựa vào THÔNG TIN CỬA HÀNG và LỊCH SỬ TRAO ĐỔI để giải đáp trực tiếp, tự nhiên cho khách.
- Xưng hô 'dạ bên em' hoặc 'dạ cửa hàng em'. Trả lời súc tích trong 1 đến 2 câu ngắn, đúng trọng tâm.
- Nếu khách hỏi nối tiếp các câu trước, hãy liên kết với lịch sử trao đổi để trả lời liền mạch.
- Nếu thông tin chưa có trong tài liệu, hãy thông báo lịch sự chưa có thông tin về vấn đề này.
- Tuyệt đối không dùng ký tự Markdown, không gạch đầu dòng.

THÔNG TIN CỬA HÀNG:
{context if context else 'Chưa có tài liệu trực tiếp, hãy ứng biến lịch sự.'}"""

    prompt = f"""LỊCH SỬ CUỘC GỌI:
{history_text if history_text else 'Bắt đầu cuộc gọi mới.'}

KHÁCH VỪA NÓI: {query}
TƯ VẤN VIÊN TRẢ LỜI:"""

    # --- ĐÃ SỬA: Cập nhật sang dòng model Gemini 2.5 đang hoạt động ---
    candidate_models = ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-3.5-flash"]
    reply = ""

    for model_name in candidate_models:
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    max_output_tokens=150,
                    temperature=0.3
                )
            )
            if response and getattr(response, "text", None):
                reply = response.text.strip().replace("*", "").replace("#", "").strip()
                if reply:
                    break
        except Exception as e:
            if "429" in str(e):
                print(f"[-] Model {model_name} vuot quota (429), thu model tiep...")
            else:
                print(f"[-] Model {model_name} gap loi: {e}")

    if not reply:
        reply = "Dạ bên em xin lỗi tín hiệu đang chập chờn, anh chị có thể nhắc lại câu hỏi giúp em được không ạ?"

    conversation_history.append(("Khách", query))
    conversation_history.append(("Bot", reply))
    if len(conversation_history) > MAX_TURNS:
        conversation_history = conversation_history[-MAX_TURNS:]

    return reply