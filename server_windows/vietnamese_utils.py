# -*- coding: utf-8 -*-
"""
Tiền/hậu xử lý STT (Whisper) cho voicebot TechPhone.

Gồm:
1. PROMPT_VI + HOTWORDS   : mớm ngữ cảnh cho Whisper (chỉ dùng cách viết ĐÚNG).
2. CORRECTIONS            : từ điển regex sửa các lỗi nhận diện hay gặp SAU khi có text.
3. is_noise_or_hallucination : lọc câu "ảo giác" Whisper hay sinh ra khi im lặng/nhiễu.
4. is_goodbye             : nhận diện câu tạm biệt (kể cả tiếng Anh).
5. WHISPER_KWARGS         : tham số giảm ảo giác (faster-whisper).
"""
import re

# ---------------------------------------------------------------------------
# 1. PROMPT MỚM NGỮ CẢNH
# Lưu ý:
# - Whisper chỉ đọc khoảng 224 token cuối của prompt, giữ ngắn gọn.
# - CHỈ ghi cách viết đúng. Không ghi biến thể phát âm sai ("Áp bồ", "Ớt bồ"...)
#   vì Whisper có thể bắt chước và in đúng các dạng sai đó ra.
# - Không mở đầu bằng câu chào ("Xin chào anh chị...") vì dễ khiến Whisper
#   tự sinh câu chào khi gặp tiếng ồn/im lặng.
# ---------------------------------------------------------------------------
PROMPT_VI = (
    "Cuộc gọi hỏi cửa hàng điện thoại TechPhone, Thế Giới Công Nghệ, "
    "đường Ba Tháng Hai, Quận 10. "
    "iPhone, Samsung Galaxy, Xiaomi, Redmi, Poco, Oppo, Reno. "
    "Pro Max, Plus, Ultra, FE, Z Fold, Z Flip. "
    "128GB, 256GB, 512GB, 1TB, hàng VN/A, nguyên seal, sạc nhanh, camera. "
    "Chính sách bảo hành, thời gian bảo hành, thu cũ đổi mới, giao hàng hỏa tốc, COD. "
    "Trả góp, Home Credit, HD Saison, Visa, Mastercard, VietQR, Apple Pay, MoMo. "
    "Giá khoảng năm triệu, mười triệu."
)

# Dùng cho faster-whisper >= 1.0 (tham số hotwords). Nếu bản cũ không có thì bỏ qua.
HOTWORDS = (
    "iPhone Samsung Galaxy Xiaomi Redmi Poco Oppo Reno TechPhone "
    "VN/A VietQR Visa Mastercard COD Home Credit HD Saison"
)

# ---------------------------------------------------------------------------
# 2. TỪ ĐIỂN SỬA LỖI (regex, không phân biệt hoa thường)
# ---------------------------------------------------------------------------
_RAW_CORRECTIONS = [
    # ---- Thương hiệu ----
    (r"\b(ai\s?phôn|ai\s?phone|ai\s?phon|i\s?phôn|iphôn|ì\s?phôn)\b", "iPhone"),
    (r"\b(sam\s?sung|sâm\s?sung|xam\s?sung|sam\s?xung|sam\s?sum)\b", "Samsung"),
    (r"\b(ga\s?lắc\s?(xi|di|si)|ga\s?lác\s?xi|galacxy)\b", "Galaxy"),
    (r"\b(xi\s?ao\s?mi|xiao\s?mi|xeo\s?mi|xéo\s?mi|siêu\s?mi|sao\s?mi)\b", "Xiaomi"),
    (r"\b(rét\s?mi|rết\s?mi|ret\s?mi|red\s?mi)\b", "Redmi"),
    (r"\b(pô\s?cô|bô\s?cô|pocco)\b", "Poco"),
    (r"\b(ốp\s?pô|óp\s?pô|ốp\s?bồ|ớp\s?pô|ốt\s?pô|ô\s?pô|op\s?po)\b", "Oppo"),
    (r"\b(áp\s?bồ|ép\s?bồ|áp\s?pồ|ép\s?pồ)\b", "Apple"),
    (r"\b(rê\s?nô|re\s?no)\b", "Reno"),
    (r"\b(tếch\s?phôn|tech\s?phôn|téc\s?phôn|tét\s?phôn)\b", "TechPhone"),

    # ---- Dòng máy ----
    (r"\b(pờ\s?rô\s?(mách|mắc|mác|max)|prô\s?(mách|mắc|mác|max)|pro\s?(mách|mắc|mác))\b", "Pro Max"),
    (r"\b(pờ\s?lát|pờ\s?lắt|plát)\b", "Plus"),
    (r"\b(an\s?tra|âu\s?tra|ul\s?tra|an\s?trà)\b", "Ultra"),
    (r"\b(zét|giét|dét|gét)\s?(phôn|phold|fold)\b", "Z Fold"),
    (r"\b(zét|giét|dét|gét)\s?(flíp|phlíp|flip|lip)\b", "Z Flip"),
    (r"\b(ép\s?i|ép\s?e|ép\s?ê)\b", "FE"),

    # ---- Thông số ----
    (r"(\d+)\s?(gi\s?bi|ghi\s?ga\s?bai|giga\s?bai|gigabyte|gb)\b", r"\1GB"),
    (r"\b(1|một)\s?(tê\s?ra\s?bai|tera\s?bai|terabyte|tb)\b", "1TB"),
    (r"\b(vê\s?en\s?a|vi\s?en\s?ây|vê\s?en\s?ây|vn\s?a)\b", "VN/A"),
    (r"\bnguyên\s?(xin|sin|xiu|siu)\b", "nguyên seal"),
    (r"\b(ca\s?mê\s?ra|ca\s?me\s?ra|cam\s?mê\s?ra)\b", "camera"),
    (r"\b(màng|mằn)\s?hình\b", "màn hình"),
    (r"\b(sát|sạt|xạc|sạch|sặc)\s?nhanh\b", "sạc nhanh"),
    (r"\b(bin|bing)\b", "pin"),
    (r"\b(dung|rung|zung)\s?(lượng|lương)\b", "dung lượng"),

    # ---- Thanh toán ----
    (r"\b(việt\s?kiu\s?a|viet\s?kiu\s?ar|việt\s?kiu|việt\s?qr)\b", "VietQR"),
    (r"\b(vi\s?sa|vi\s?za)\b", "Visa"),
    (r"\b(mát\s?(tơ|xờ|sờ|tờ)\s?các|mas\s?tơ\s?các|mát\s?tơ\s?card)\b", "Mastercard"),
    (r"\b(cô\s?đê|cờ\s?ô\s?đê|co\s?đê)\b", "COD"),
    (r"\b(hom|hôm)\s?(cờ\s?rê\s?đít|crê\s?đít|credit)\b", "Home Credit"),
    (r"\b(hát\s?đê|ết\s?đê|hắc\s?đê|hd)\s?(sai\s?dông|sê\s?dông|sài\s?gòn|saison)\b", "HD Saison"),
    (r"\b(ép\s?bồ|áp\s?bồ|apple)\s?(pê|pay|pây)\b", "Apple Pay"),
    (r"\b(mô\s?mô|mo\s?mo)\b", "MoMo"),
    (r"\b(da\s?lô\s?pê|gia\s?lô\s?pay|da\s?lo\s?pay|zalo\s?pay)\b", "ZaloPay"),
    (r"\b(chả|trả)\s?(gốp|cóp|góc|gốc)\b", "trả góp"),
    (r"\bchuyển\s?(khoảng|khoả)\b", "chuyển khoản"),
    (r"\b(quét|quẹt|quẹc|quẹp)\s?(thể|thẽ|thẻ)\b", "quẹt thẻ"),
    (r"\b(miển|miến|miễn)\s?(fi|phi|phí)\b", "miễn phí"),
    (r"\bthanh\s?(toàn|tuán)\b", "thanh toán"),
    (r"\b(một|hai|ba|bốn|năm|sáu|bảy|tám|chín|mười|\d+)\s?(chiệu|triều)\b", r"\1 triệu"),
    (r"\bbao\s?nhiều\b", "bao nhiêu"),
    (r"\b(dá|rá|zá)\s?bao\b", "giá bao"),

    # ---- Chính sách / dịch vụ ----
    (r"\b(kính|chính|chín|chình|tính|kinh)\s?sách\b", "chính sách"),
    (r"\b(hẹn|hời|thơi|thờ|tờ)\s?gian\b", "thời gian"),
    (r"\b(bảo|báo|bão|bạo)\s?(hàng|hanh|hạnh)\b", "bảo hành"),
    (r"\b(chính|chín|chình)\s?(hàng|hãn|hảng)\b", "chính hãng"),
    (r"\b(hỏa|hoả|họa|hóa)\s?(tốt|tộc|tóc)\b", "hỏa tốc"),
    (r"\bthu\s?(củ|cụ)\s?đổi\s?mới\b", "thu cũ đổi mới"),
    (r"\b(khuyến|huyến|khuyển)\s?(mại|mải)\b", "khuyến mãi"),
    (r"\b(tư|từ|tứ)\s?(vẫn|vắn|vẩn)\b", "tư vấn"),
    (r"\b(dao|rao|zao)\s?hàng\b", "giao hàng"),
    (r"\b(cương|cuông)\s?(lực|lức|lụt)\b", "cường lực"),
    (r"\b(úp|ốt|óp)\s?(lưng|lứng)\b", "ốp lưng"),
    (r"\b(cồn|cón|còng)\s?hàng\b", "còn hàng"),

    # ---- Cửa hàng / địa điểm ----
    (r"\b(của|cưa)\s?(hàng|hang)\b", "cửa hàng"),
    (r"\b(dị|vì)\s?(trí|chí|tri)\b", "vị trí"),
    (r"\b(địa|điạ|đĩa)\s?(chị|chỉ)\b", "địa chỉ"),
    (r"\b(giờ|dờ)\s?(mờ|mỏ|mở)\s?(của|cửa)\b", "giờ mở cửa"),
    (r"\b(hót|hốt|hot)\s?(lai|lain|lin|line)\b", "hotline"),
    (r"\bba\s?tháng\s?(hay|hái|2)\b", "Ba Tháng Hai"),
    (r"\b3\s?/\s?2\b", "Ba Tháng Hai"),

    # ---- Chung ----
    (r"\bđiện\s?(hỏi|thoái|thoải|thoài|thoa)\b", "điện thoại"),
]

CORRECTIONS = [(re.compile(p, re.IGNORECASE | re.UNICODE), r) for p, r in _RAW_CORRECTIONS]


def fix_transcript(text: str) -> str:
    """Sửa các lỗi chính tả/phát âm hay gặp của STT trước khi đưa vào RAG."""
    out = text.strip()
    for pattern, repl in CORRECTIONS:
        out = pattern.sub(repl, out)
    return re.sub(r"\s{2,}", " ", out).strip()


# ---------------------------------------------------------------------------
# 3. LỌC ẢO GIÁC / NHIỄU
# ---------------------------------------------------------------------------
HALLUCINATION_PHRASES = [
    "xin chào tất cả mọi người",
    "xin chào các bạn",
    "chào các bạn",
    "hãy subscribe cho kênh",
    "hãy đăng ký kênh",
    "đừng quên đăng ký kênh",
    "ghiền mì gõ",
    "để không bỏ lỡ những video hấp dẫn",
    "cảm ơn các bạn đã theo dõi",
    "cảm ơn các bạn đã xem video",
    "hẹn gặp lại các bạn trong những video tiếp theo",
    "hẹn gặp lại các bạn",
    "phụ đề bởi",
    "subtitles by",
    "amara.org",
    "like và share",
]


def _normalize(text: str) -> str:
    return re.sub(r"[^\w\s]", " ", text.lower(), flags=re.UNICODE).strip()


def is_noise_or_hallucination(text: str) -> bool:
    """True nếu câu nhiều khả năng là ảo giác của Whisper (không phải khách nói)."""
    t = _normalize(text)
    if not t:
        return True
    if any(p in t for p in HALLUCINATION_PHRASES):
        return True
    words = t.split()
    # lặp một từ nhiều lần liên tiếp: "tốt tốt tốt tốt", "ừ ừ ừ ừ"
    if len(words) >= 4 and len(set(words)) == 1:
        return True
    return False


# ---------------------------------------------------------------------------
# 4. NHẬN DIỆN CÂU TẠM BIỆT
# ---------------------------------------------------------------------------
_GOODBYE = re.compile(
    r"\b(bye(\s?bye)?|bai(\s?bai)?|tạm biệt|hẹn gặp lại|cảm ơn( em| bạn)?|ok cảm ơn|thôi nhé|vậy nhé|vậy nha|thank(s| you)?)\b",
    re.IGNORECASE | re.UNICODE,
)


def is_goodbye(text: str) -> bool:
    return bool(_GOODBYE.search(text))


# ---------------------------------------------------------------------------
# 5. THAM SỐ WHISPER GIẢM ẢO GIÁC (faster-whisper)
# ---------------------------------------------------------------------------
WHISPER_KWARGS = dict(
    language="vi",
    initial_prompt=PROMPT_VI,
    hotwords=HOTWORDS,                      # bỏ dòng này nếu faster-whisper < 1.0
    beam_size=5,
    temperature=0.0,
    vad_filter=True,                        # cắt đoạn im lặng/nhiễu trước khi nhận diện
    vad_parameters=dict(min_silence_duration_ms=500),
    condition_on_previous_text=False,       # tránh lặp/lan truyền lỗi giữa các câu
    no_speech_threshold=0.6,
    log_prob_threshold=-1.0,
    compression_ratio_threshold=2.4,
)

# Cách dùng:
#   segments, info = model.transcribe(audio_path, **WHISPER_KWARGS)
#   raw = " ".join(s.text for s in segments).strip()
#   if is_noise_or_hallucination(raw):
#       -> bỏ qua, không gọi RAG, bot nói "Dạ em chưa nghe rõ, anh chị nhắc lại giúp em ạ"
#   text = fix_transcript(raw)
#   -> đưa `text` vào RAG + LLM