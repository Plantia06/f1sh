"""Gemini API Tour Guide engine for War Remnants Museum (Bảo tàng Chứng tích Chiến tranh).

Highlights:
- Grounded in 166 bilingual museum exhibit records + intelligent historical/contextual expansion.
- Follow-up context-aware retrieval (stays locked on the active exhibit/floor across turns).
- Natural tour-guide conversation (no repetitive greetings, no off-topic pivots).
- Fast streaming via `generate_content_stream` + `thinking_level="MINIMAL"`.
- 2-Stage Real-World Image Recognition (OCR + zero-shot artifact recognition + visual verification).
- Dual web enrichment: Gemini Google Search Grounding + instant free Wikipedia VI/EN fallback.
"""
from __future__ import annotations

import io
import json
import os
import pathlib
import re
from typing import Any, Iterator

from google import genai
from google.genai import types
from PIL import Image

from core.retriever import MuseumKnowledgeBase, normalize_text
from core.web_enricher import fetch_historical_context

DEFAULT_MODEL = "gemini-3.1-flash-lite"
FALLBACK_MODELS = ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite"]

PRACTICAL_WEB_PATTERNS = [
    r"\bdia chi\b", r"\bo dau\b", r"\bduong di\b", r"\bcach di\b", r"\bxe buyt\b", r"\bxe bus\b",
    r"\bgio mo cua\b", r"\bgio dong cua\b", r"\bmay gio\b", r"\bmo cua\b", r"\bdong cua\b",
    r"\bgia ve\b", r"\bve vao\b", r"\bmua ve\b", r"\bdat ve\b", r"\bmien phi ve\b", r"\bgiam gia ve\b",
    r"\bgui xe\b", r"\bbai do xe\b", r"\bso dien thoai\b", r"\bhotline\b", r"\bwebsite\b", r"\btrang web\b",
    r"\bnghi le\b", r"\bthu may\b", r"\bcuoi tuan\b", r"\bquy dinh\b", r"\btrang phuc\b", r"\bchup anh duoc khong\b",
    r"\bgan bao tang\b", r"\bquan an gan\b", r"\bthue tai nghe\b", r"\baudio guide\b",
    r"\baddress\b", r"\blocation\b", r"\bwhere is\b", r"\bhow to get\b", r"\bdirections\b",
    r"\bopening hours\b", r"\bopen hours\b", r"\bclosing time\b", r"\bwhen is it open\b",
    r"\bticket\b", r"\bentrance fee\b", r"\badmission\b", r"\bprice\b", r"\bparking\b",
    r"\bphone\b", r"\bcontact\b", r"\bholiday\b", r"\bdress code\b",
]

# Analytical / comparative / deeper historical questions that benefit from broader historical & web context
EXPANDED_HISTORY_PATTERNS = [
    r"\bso sanh\b", r"\bkhac nhau\b", r"\bgiong nhau\b", r"\bnhieu hon\b", r"\bpho bien hon\b",
    r"\bmanh hon\b", r"\bnguy hiem hon\b", r"\bpho bien nhat\b", r"\bnhieu nhat\b", r"\bnoi tieng nhat\b",
    r"\btai sao\b", r"\bvi sao\b", r"\bnguyen nhan\b", r"\bhau qua\b", r"\bboi canh\b", r"\bdien bien\b",
    r"\blịch su\b", r"\blich su\b", r"\bnguon goc\b", r"\bthong so\b", r"\btam ban\b", r"\bsuc cong pha\b",
    r"\bsau chien tranh\b", r"\bngay nay\b", r"\bhien nay\b", r"\bcon ton tai\b", r"\bbao nhieu\b",
    r"\bcompare\b", r"\bdifference\b", r"\bmore common\b", r"\bmore widely\b", r"\bmost used\b",
    r"\bwhy\b", r"\bbackground\b", r"\bhistory of\b", r"\bspecs\b", r"\brange\b",
]

OVERVIEW_PATTERNS = [
    r"\bco nhung gi\b", r"\bco gi\b", r"\btrung bay gi\b", r"\bchu de\b", r"\btong quan\b",
    r"\bke ten\b", r"\bdanh sach\b", r"\blo trinh\b", r"\bgoi y tham quan\b", r"\bnen xem gi\b",
    r"\bwhat is on\b", r"\boverview\b", r"\bhighlights\b", r"\bwhat to see\b", r"\bitinerary\b",
]

FOLLOWUP_HINTS = [
    r"\bloai nao\b", r"\bloai sung nao\b", r"\bcai nao\b", r"\bkhau nao\b", r"\bcai do\b",
    r"\bno\b", r"\bchung\b", r"\bhien vat do\b", r"\bnhieu hon\b", r"\bmanh hon\b",
    r"\bso sanh\b", r"\bkhac nhau\b", r"\bcon gi nua\b", r"\bke them\b", r"\bchi tiet hon\b",
    r"\btai sao\b", r"\bvi sao\b", r"\bwhich one\b", r"\bwhich\b", r"\bcompare them\b", r"\btell me more\b",
]

PRACTICAL_FALLBACK_INFO = """
THÔNG TIN THAM QUAN THAM KHẢO (Bảo tàng Chứng tích Chiến tranh — TP. Hồ Chí Minh):
- Địa chỉ: 28 Võ Văn Tần, Phường Võ Thị Sáu, Quận 3, TP. Hồ Chí Minh.
- Giờ mở cửa tham khảo: 07:30 – 17:30 hàng ngày (kể cả ngày lễ, Tết; quầy vé thường ngưng bán khoảng 17:00).
- Giá vé tham khảo: 40.000 VNĐ/người lớn; có chính sách miễn/giảm vé cho học sinh, sinh viên, trẻ em, người cao tuổi và các đối tượng chính sách theo quy định hiện hành.
- Website chính thức: baotangchungtichchientranh.vn.
"""


def _prepare_pil_image(img: Image.Image, max_side: int = 960) -> Image.Image:
    if img.mode != "RGB":
        img = img.convert("RGB")
    w, h = img.size
    if max(w, h) > max_side:
        scale = max_side / float(max(w, h))
        img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)
    return img


def _load_image_from_bytes(raw: bytes, max_side: int = 960) -> Image.Image:
    return _prepare_pil_image(Image.open(io.BytesIO(raw)), max_side=max_side)


def _load_image_from_path(path: pathlib.Path, max_side: int = 512) -> Image.Image | None:
    if not path.exists():
        return None
    try:
        return _prepare_pil_image(Image.open(path), max_side=max_side)
    except Exception:
        return None


def needs_web_search(message: str, force_web: bool = False) -> bool:
    if force_web:
        return True
    norm = normalize_text(message)
    return any(re.search(pat, norm) for pat in PRACTICAL_WEB_PATTERNS)


def needs_expanded_history(message: str) -> bool:
    norm = normalize_text(message)
    return any(re.search(pat, norm) for pat in EXPANDED_HISTORY_PATTERNS)


def is_overview_query(message: str) -> bool:
    norm = normalize_text(message)
    return any(re.search(pat, norm) for pat in OVERVIEW_PATTERNS)


def is_followup_query(message: str, history: list[dict[str, str]]) -> bool:
    if not history:
        return False
    norm = normalize_text(message)
    if len(norm.split()) <= 9:
        return True
    return any(re.search(pat, norm) for pat in FOLLOWUP_HINTS)


def detect_mentioned_floor(text: str) -> str | None:
    norm = normalize_text(text)
    if re.search(r"\btang\s*g\b|\btang\s*tret\b|\bground\s*floor\b", norm):
        return "tang_g"
    if re.search(r"\btang\s*1\b|\b1st\s*floor\b|\bfirst\s*floor\b", norm):
        return "tang_1"
    if re.search(r"\btang\s*2\b|\b2nd\s*floor\b|\bsecond\s*floor\b", norm):
        return "tang_2"
    if re.search(r"\bhoi\s*niem\b|\brequiem\b|\btab\s*4\b", norm):
        return "tab_4"
    return None


def _extract_web_sources(response: Any) -> list[dict[str, str]]:
    sources: list[dict[str, str]] = []
    seen: set[str] = set()
    try:
        candidates = getattr(response, "candidates", None) or []
        if not candidates:
            return []
        gm = getattr(candidates[0], "grounding_metadata", None)
        if not gm:
            return []
        chunks = getattr(gm, "grounding_chunks", None) or []
        for ch in chunks:
            web = getattr(ch, "web", None)
            if not web:
                continue
            uri = getattr(web, "uri", None) or ""
            title = getattr(web, "title", None) or uri
            if uri and uri not in seen:
                seen.add(uri)
                sources.append({"title": title, "url": uri})
    except Exception:
        pass
    return sources[:5]


def _extract_json_block(text: str) -> dict[str, Any]:
    text = text.strip()
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return {}
    try:
        return json.loads(m.group(0))
    except Exception:
        return {}


class MuseumTourGuide:
    def __init__(self, kb: MuseumKnowledgeBase, data_dir: pathlib.Path) -> None:
        self.kb = kb
        self.data_dir = data_dir
        self._compact_catalog = kb.build_compact_catalog()
        self._client_cache: dict[str, genai.Client] = {}

    def _get_client(self, api_key_override: str | None = None) -> tuple[genai.Client, str]:
        api_key = (api_key_override or os.getenv("GEMINI_API_KEY") or "").strip()
        if not api_key or api_key == "your_gemini_api_key_here":
            raise ValueError(
                "Chưa có GEMINI_API_KEY. Hãy dán API Key từ Google AI Studio (aistudio.google.com) "
                "vào nút Cài đặt hoặc trong file .env."
            )
        if api_key not in self._client_cache:
            self._client_cache[api_key] = genai.Client(api_key=api_key)
        model = (os.getenv("GEMINI_MODEL") or DEFAULT_MODEL).strip()
        if model in {"gemini-2.5-flash", "gemini-2.5-flash-lite"}:
            model = DEFAULT_MODEL
        return self._client_cache[api_key], model

    def _make_config(
        self,
        model: str,
        system_instruction: str | None = None,
        temperature: float = 0.4,
        response_mime_type: str | None = None,
        tools: list[Any] | None = None,
    ) -> types.GenerateContentConfig:
        kwargs: dict[str, Any] = {"temperature": temperature}
        if system_instruction:
            kwargs["system_instruction"] = system_instruction
        if response_mime_type:
            kwargs["response_mime_type"] = response_mime_type
        if tools:
            kwargs["tools"] = tools
        if "3.1-flash-lite" in model or "3.5-flash" in model:
            kwargs["thinking_config"] = types.ThinkingConfig(thinking_level="MINIMAL")
        return types.GenerateContentConfig(**kwargs)

    def _candidate_models(self, primary: str) -> list[str]:
        out = [primary]
        for m in FALLBACK_MODELS:
            if m not in out:
                out.append(m)
        return out

    def _call_generate(
        self,
        client: genai.Client,
        primary_model: str,
        contents: Any,
        system_instruction: str | None = None,
        temperature: float = 0.35,
        response_mime_type: str | None = None,
        tools: list[Any] | None = None,
    ) -> tuple[Any, str]:
        last_err: Exception | None = None
        for model in self._candidate_models(primary_model):
            try:
                cfg = self._make_config(
                    model,
                    system_instruction=system_instruction,
                    temperature=temperature,
                    response_mime_type=response_mime_type,
                    tools=tools,
                )
                return client.models.generate_content(model=model, contents=contents, config=cfg), model
            except Exception as exc:
                last_err = exc
                msg = str(exc)
                if "400" in msg and "Thinking" in msg:
                    try:
                        cfg2 = types.GenerateContentConfig(
                            temperature=temperature,
                            system_instruction=system_instruction,
                            response_mime_type=response_mime_type,
                            tools=tools,
                        )
                        return client.models.generate_content(model=model, contents=contents, config=cfg2), model
                    except Exception as exc2:
                        last_err = exc2
                        msg = str(exc2)
                if any(code in msg for code in ("503", "UNAVAILABLE", "404", "NOT_FOUND")):
                    continue
                raise
        assert last_err is not None
        raise last_err

    def _stream_generate(
        self,
        client: genai.Client,
        primary_model: str,
        contents: Any,
        system_instruction: str | None = None,
        temperature: float = 0.4,
        tools: list[Any] | None = None,
    ) -> Iterator[tuple[str, Any]]:
        last_err: Exception | None = None
        for model in self._candidate_models(primary_model):
            yielded_any = False
            try:
                cfg = self._make_config(
                    model,
                    system_instruction=system_instruction,
                    temperature=temperature,
                    tools=tools,
                )
                for chunk in client.models.generate_content_stream(model=model, contents=contents, config=cfg):
                    yielded_any = True
                    yield (chunk.text or ""), chunk
                return
            except Exception as exc:
                last_err = exc
                msg = str(exc)
                if not yielded_any and "400" in msg and "Thinking" in msg:
                    try:
                        cfg2 = types.GenerateContentConfig(
                            temperature=temperature,
                            system_instruction=system_instruction,
                            tools=tools,
                        )
                        for chunk in client.models.generate_content_stream(model=model, contents=contents, config=cfg2):
                            yielded_any = True
                            yield (chunk.text or ""), chunk
                        return
                    except Exception as exc2:
                        last_err = exc2
                        msg = str(exc2)
                if not yielded_any and any(code in msg for code in ("503", "UNAVAILABLE", "404", "NOT_FOUND")):
                    continue
                raise
        if last_err:
            raise last_err

    def _language_instruction(self, language: str) -> str:
        if language == "vi":
            return "Trả lời bằng tiếng Việt tự nhiên, mạch lạc và tôn trọng lịch sử."
        if language == "en":
            return "Respond in natural, respectful, well-structured English."
        return "Trả lời đúng ngôn ngữ du khách đang dùng (tiếng Việt hoặc tiếng Anh)."

    def _base_persona(self, language: str, has_history: bool = False) -> str:
        greeting_rule = (
            "- Đang trò chuyện nối tiếp: KHÔNG chào hỏi lại, không viết 'Chào bạn...'; đáp thẳng vào câu hỏi một cách tự nhiên như đang đi cạnh nhau trong bảo tàng."
            if has_history
            else "- Mở đầu gần gũi, ngắn gọn (không dùng câu khuôn mẫu AI như 'Chào bạn, rất vui được hỗ trợ bạn tìm hiểu sâu hơn...')."
        )
        return f"""Bạn là một **hướng dẫn viên du lịch trẻ trung, am hiểu và tận tâm** đang trực tiếp dẫn du khách dạo quanh **Bảo tàng Chứng tích Chiến tranh (TP. Hồ Chí Minh)**.

GIỌNG VĂN & CÁCH KỂ CHUYỆN (RẤT QUAN TRỌNG — TUYỆT ĐỐI KHÔNG VIẾT KIỂU BÀI LUẬN MÁY MÓC):
{greeting_rule}
- Xưng hô tự nhiên, gần gũi (**mình – bạn** khi nói tiếng Việt) nhưng vẫn giữ sự trang trọng, trân trọng với các chủ đề lịch sử nhạy cảm (như chất độc da cam, nạn nhân chiến tranh, phóng viên tử nạn).
- **TRÁNH HOÀN TOÀN văn phong khuôn mẫu kiểu AI / bài văn nghị luận**:
  - KHÔNG mở bài kiểu *"Để trả lời câu hỏi của bạn, chúng ta cần phân tích..."*.
  - KHÔNG đặt tiêu đề khô cứng kiểu *"1. Phân tích từ tư liệu Bảo tàng"*, *"2. Góc nhìn lịch sử và quân sự mở rộng"*, *"Kết luận:"*, hay in dòng *"Gợi ý câu hỏi nối tiếp:"* và đường kẻ `---`.
  - Thay vào đó, hãy dẫn dắt tự nhiên như người thật nói chuyện: dùng các cụm chuyển ý mềm mại như *"Trong giới hạn những hiện vật trưng bày ở Tầng 2..."*, *"Nhìn rộng ra bối cảnh chiến trường thời đó..."*, *"Điểm thú vị là..."*, *"Nói gọn lại thì..."*.
- Chia đoạn ngắn gọn, dễ đọc; chỉ dùng gạch đầu dòng khi thật sự giúp so sánh rõ ràng, không lạm dụng đề mục số 1, 2, 3.
- Kết thúc bằng một lời gợi mở tự nhiên như đang đứng cạnh khách (ví dụ: *"Nếu bạn thích, mình kể thêm sự khác nhau giữa khẩu cối 60mm và 81mm ngay kế bên nhé?"*) — tuyệt đối không ghi nhãn "Gợi ý câu hỏi nối tiếp:".
- {self._language_instruction(language)}

KIẾN THỨC & ĐỘ CHÍNH XÁC:
1. **Bám sát tư liệu bảo tàng**: Đúng tên hiện vật, vị trí tầng và số liệu trong TƯ LIỆU BẢO TÀNG (4 khu vực: *Tầng G — Thế giới ủng hộ & khắc phục bom mìn*; *Tầng 1 — Hậu quả chất độc da cam*; *Tầng 2 — Vũ khí chiến tranh, Hiệp định Giơ-ne-vơ 1954 & Luật 10/59*; *Triển lãm Hồi niệm Requiem*). Không bịa chi tiết bảng trưng bày hay bịa khu vực không có.
2. **Mở rộng hợp lý khi khách hỏi sâu/so sánh**: Kết hợp mượt mà tư liệu bảo tàng với kiến thức lịch sử thực tế và tài liệu web kèm theo để trả lời thẳng, có lý giải thuyết phục (nói khéo đâu là trong phạm vi bảo tàng, đâu là bối cảnh lịch sử rộng hơn).
3. **Giữ đúng mạch câu hỏi**: Không nhảy sang tầng hay chủ đề không liên quan. Chỉ từ chối nhẹ nhàng nếu khách hỏi việc hoàn toàn ngoài phạm vi bảo tàng/lịch sử (như viết code, giải toán).
"""

    def _stage1_identify_image(
        self,
        client: genai.Client,
        model: str,
        visitor_img: Image.Image,
        user_message: str,
        floor_code: str | None,
    ) -> dict[str, Any]:
        catalog = self.kb.build_compact_catalog(floor_code) if (floor_code and floor_code != "all") else self._compact_catalog

        prompt = f"""Phân tích ảnh thực tế cho Bảo tàng Chứng tích Chiến tranh (TP.HCM).
Câu hỏi khách: "{user_message or 'Đây là hiện vật gì?'}"

1. Đọc chữ/tên/số trên bảng chú thích hoặc biển phòng trong ảnh (OCR) nếu có.
2. Nhận diện vật thể/vũ khí/ảnh lịch sử/không gian trong ảnh (kể cả khi không có bảng chữ).
3. Chọn tối đa 3 mã hiện vật (`candidate_ids`) khớp nhất từ danh mục dưới đây.

DANH MỤC:
{catalog}

Trả về DUY NHẤT JSON hợp lệ:
{{"ocr_text":"","visual_description":"","candidate_ids":["ID1"],"confidence":"high|medium|low|none","is_museum_related":true}}
"""
        resp, _ = self._call_generate(
            client=client,
            primary_model=model,
            contents=[visitor_img, prompt],
            temperature=0.1,
            response_mime_type="application/json",
        )
        parsed = _extract_json_block(resp.text or "")
        return {
            "ocr_text": str(parsed.get("ocr_text") or "").strip(),
            "visual_description": str(parsed.get("visual_description") or "").strip(),
            "candidate_ids": [str(x) for x in (parsed.get("candidate_ids") or []) if isinstance(x, str)],
            "confidence": str(parsed.get("confidence") or "low").lower(),
            "is_museum_related": bool(parsed.get("is_museum_related", True)),
        }

    def _build_contextual_search_query(
        self,
        user_msg: str,
        history: list[dict[str, str]],
        floor_code: str | None,
    ) -> tuple[str, str | None]:
        """Keep follow-up queries anchored to the previous turn's exhibit topic & floor."""
        mentioned_now = detect_mentioned_floor(user_msg)
        effective_floor = floor_code if (floor_code and floor_code != "all") else mentioned_now

        if not is_followup_query(user_msg, history):
            return user_msg, effective_floor

        recent_ctx = " ".join((t.get("content") or "")[:320] for t in history[-2:])
        if not effective_floor:
            effective_floor = detect_mentioned_floor(recent_ctx)

        # Combine current question with key terms from the previous turn so BM25 stays on topic
        combined_query = f"{user_msg} {recent_ctx[:260]}"
        return combined_query, effective_floor

    def _build_wiki_queries(
        self,
        user_msg: str,
        retrieved: list[dict[str, Any]],
        is_practical: bool,
    ) -> list[str]:
        if is_practical:
            return ["Bảo tàng Chứng tích chiến tranh"]
        queries: list[str] = []
        # Use top 2 matched exhibit titles so Wikipedia fetches accurate historical context for those exact exhibits
        for ex in retrieved[:2]:
            t = (ex.get("title_vi") or "").strip()
            if t and len(t) <= 80:
                queries.append(t)
            elif ex.get("title_en"):
                queries.append(ex["title_en"][:70])
        if not queries:
            queries.append(f"{user_msg} Chiến tranh Việt Nam")
        return queries[:2]

    def _prepare_text_turn(
        self,
        user_msg: str,
        history: list[dict[str, str]],
        floor_code: str | None,
        allow_web_search: bool,
        force_web_search: bool,
    ) -> dict[str, Any]:
        search_query, effective_floor = self._build_contextual_search_query(user_msg, history, floor_code)
        is_practical = needs_web_search(user_msg, force_web=force_web_search)
        is_expanded = needs_expanded_history(user_msg)
        use_web = allow_web_search and (is_practical or is_expanded)

        retrieved = self.kb.search(search_query, floor_code=effective_floor, top_k=6)
        if not retrieved and effective_floor:
            retrieved = self.kb.get_floor_exhibits(effective_floor, limit=5)

        overview_block = ""
        if is_overview_query(user_msg) or not retrieved:
            floors_desc = "\n".join(
                f"- **{f['label_vi']}**: {f['theme_vi']} ({f['count']} mục)"
                for f in self.kb.stats()["floors"]
            )
            if effective_floor:
                floor_list = self.kb.build_compact_catalog(effective_floor)
                overview_block = f"\nTỔNG QUAN CÁC TẦNG:\n{floors_desc}\n\nDANH MỤC KHU VỰC {effective_floor}:\n{floor_list}\n"
            else:
                overview_block = f"\nTỔNG QUAN CÁC TẦNG:\n{floors_desc}\n"

        exhibits_context = (
            self.kb.format_exhibits_context(retrieved, max_chars=7500)
            if retrieved
            else "(Không có mục hiện vật khớp trực tiếp.)"
        )
        history_text = self._format_history(history)

        return {
            "is_practical": is_practical,
            "is_expanded": is_expanded,
            "use_web": use_web,
            "retrieved": retrieved,
            "overview_block": overview_block,
            "exhibits_context": exhibits_context,
            "history_text": history_text,
        }

    def stream_chat(
        self,
        message: str,
        history: list[dict[str, str]] | None = None,
        floor_code: str | None = None,
        language: str = "auto",
        allow_web_search: bool = True,
        force_web_search: bool = False,
        image_bytes: bytes | None = None,
        api_key_override: str | None = None,
    ) -> Iterator[dict[str, Any]]:
        client, model = self._get_client(api_key_override)
        history = history or []
        has_history = len(history) > 0
        user_msg = (message or "").strip()

        # --- IMAGE PATH (2-stage vision + streaming reply) ---
        if image_bytes:
            yield {"type": "status", "text": "Đang đọc ảnh & lọc ứng viên trong 166 hiện vật..."}
            visitor_img = _load_image_from_bytes(image_bytes, max_side=960)
            triage = self._stage1_identify_image(client, model, visitor_img, user_msg, floor_code)

            candidates = self.kb.get_by_ids(triage["candidate_ids"])
            search_query = " ".join(filter(None, [triage["ocr_text"], triage["visual_description"], user_msg]))
            if search_query:
                bm25_hits = self.kb.search(search_query, floor_code=floor_code, top_k=3)
                seen_ids = {c["id"] for c in candidates}
                for hit in bm25_hits:
                    if hit["id"] not in seen_ids and len(candidates) < 3:
                        candidates.append(hit)
                        seen_ids.add(hit["id"])
            candidates = candidates[:3]

            yield {"type": "meta", "mode": "vision_2stage", "used_web_search": False}

            contents: list[Any] = [
                "ẢNH DU KHÁCH CHỤP THỰC TẾ (có thể khác góc, ánh sáng yếu hoặc chụp toàn cảnh hiện vật không kèm bảng tên):",
                visitor_img,
            ]
            for idx, ex in enumerate(candidates, start=1):
                contents.append(
                    f"\n--- ỨNG VIÊN #{idx} | {ex['id']} | {ex['floor_vi']} ---\n"
                    f"Tiêu đề: {ex['title_vi']}\nNội dung:\n{ex['content'][:1600]}\n"
                )
                if ex.get("images"):
                    ref_img = _load_image_from_path(self.data_dir / ex["images"][0], max_side=512)
                    if ref_img is not None:
                        contents.append(f"(Ảnh mẫu {ex['id']} — có thể chủ yếu chụp bảng chú thích):")
                        contents.append(ref_img)

            question_part = user_msg or "Hãy nhận diện hiện vật trong ảnh này và thuyết minh như hướng dẫn viên."
            contents.append(
                f"{self._format_history(history)}"
                f"OCR: {triage['ocr_text'] or 'không rõ'} | Mô tả: {triage['visual_description']}\n"
                f"Đối chiếu ảnh khách chụp với các ứng viên (lưu ý ảnh mẫu có thể chỉ chụp bảng chữ; nếu ảnh khách chụp toàn cảnh khớp rõ tên/mô tả hiện vật thì xác nhận đúng hiện vật đó và bổ sung thêm bối cảnh lịch sử súc tích nếu hữu ích). "
                f"Nếu 2 hiện vật gần giống nhau, nêu ngắn gọn cả 2 để khách xác nhận. Nếu hoàn toàn không thuộc bảo tàng, từ chối khéo léo không đoán bừa.\n"
                f"Câu hỏi: {question_part}"
            )

            full_chunks: list[str] = []
            for delta, _ in self._stream_generate(
                client=client,
                primary_model=model,
                contents=contents,
                system_instruction=self._base_persona(language, has_history=has_history),
                temperature=0.3,
            ):
                if delta:
                    full_chunks.append(delta)
                    yield {"type": "delta", "text": delta}

            reply_text = "".join(full_chunks).strip()
            shown = (
                []
                if (not triage["is_museum_related"] and triage["confidence"] == "none")
                else self._pick_cited_exhibits(reply_text, candidates, max_items=3)
            )
            yield {
                "type": "done",
                "mode": "vision_2stage",
                "used_web_search": False,
                "exhibits": [self._serialize_exhibit_card(ex) for ex in shown],
                "web_sources": [],
            }
            return

        # --- TEXT / EXPANDED HISTORICAL + WEB PATH ---
        prep = self._prepare_text_turn(
            user_msg=user_msg,
            history=history,
            floor_code=floor_code,
            allow_web_search=allow_web_search,
            force_web_search=force_web_search,
        )

        web_sources: list[dict[str, str]] = []
        wiki_block = ""
        used_web = False

        if prep["use_web"]:
            # Fast parallel Wikipedia lookup (~0.5s) as reliable free web context
            wiki_queries = self._build_wiki_queries(user_msg, prep["retrieved"], prep["is_practical"])
            wiki_text, wiki_sources = fetch_historical_context(wiki_queries, max_results=3)
            if wiki_text:
                wiki_block = f"\nTÀI LIỆU MỞ RỘNG TỪ WEB (WIKIPEDIA):\n{wiki_text}\n"
                web_sources = wiki_sources
                used_web = True

        practical_note = f"\n{PRACTICAL_FALLBACK_INFO}\n" if prep["is_practical"] else ""
        extra_guidance = ""
        if prep["is_expanded"]:
            extra_guidance = (
                "\nLƯU Ý CHO CÂU HỎI SO SÁNH / HỎI SÂU NÀY:\n"
                "- Trả lời thẳng vào ý chính ngay câu đầu, sau đó giải thích tự nhiên bằng cách lồng ghép "
                "'trong giới hạn hiện vật tại bảo tàng' với 'bối cảnh lịch sử thực tế' (không chia mục 1, 2 hay 'Kết luận:' cứng nhắc).\n"
                "- Giữ đúng chủ đề các hiện vật vừa nhắc ở lượt trước, không lái sang tầng khác.\n"
            )

        system_inst = self._base_persona(language, has_history=has_history) + extra_guidance
        user_prompt = (
            f"{prep['history_text']}"
            f"{prep['overview_block']}"
            f"{practical_note}"
            f"{wiki_block}\n"
            f"TƯ LIỆU HIỆN VẬT TẠI BẢO TÀNG:\n{prep['exhibits_context']}\n\n"
            f"CÂU HỎI CỦA DU KHÁCH: {user_msg}"
        )

        full_chunks = []

        # For practical live queries, also attempt Gemini Google Search Grounding first
        if prep["use_web"] and prep["is_practical"]:
            try:
                stream_iter = self._stream_generate(
                    client=client,
                    primary_model=model,
                    contents=user_prompt,
                    system_instruction=system_inst,
                    temperature=0.35,
                    tools=[types.Tool(google_search=types.GoogleSearch())],
                )
                first_emitted = False
                for delta, raw_chunk in stream_iter:
                    if not first_emitted:
                        used_web = True
                        first_emitted = True
                        yield {"type": "meta", "mode": "web_grounded", "used_web_search": True}
                    if delta:
                        full_chunks.append(delta)
                        yield {"type": "delta", "text": delta}
                    srcs = _extract_web_sources(raw_chunk)
                    if srcs:
                        web_sources = srcs
                reply_text = "".join(full_chunks).strip()
                cited = self._pick_cited_exhibits(reply_text, prep["retrieved"], max_items=3)
                yield {
                    "type": "done",
                    "mode": "web_grounded",
                    "used_web_search": True,
                    "exhibits": [self._serialize_exhibit_card(ex) for ex in cited],
                    "web_sources": web_sources,
                }
                return
            except Exception:
                # Fall through cleanly to streaming with Wikipedia + built-in visitor info!
                pass

        mode = "web_grounded" if used_web else "museum_rag"
        yield {"type": "meta", "mode": mode, "used_web_search": used_web}

        for delta, _ in self._stream_generate(
            client=client,
            primary_model=model,
            contents=user_prompt,
            system_instruction=system_inst,
            temperature=0.55,
        ):
            if delta:
                full_chunks.append(delta)
                yield {"type": "delta", "text": delta}

        reply_text = "".join(full_chunks).strip()
        cited = self._pick_cited_exhibits(reply_text, prep["retrieved"], max_items=3)
        yield {
            "type": "done",
            "mode": mode,
            "used_web_search": used_web,
            "exhibits": [self._serialize_exhibit_card(ex) for ex in cited],
            "web_sources": web_sources,
        }

    def chat(self, **kwargs: Any) -> dict[str, Any]:
        chunks: list[str] = []
        final_meta: dict[str, Any] = {
            "mode": "museum_rag",
            "used_web_search": False,
            "exhibits": [],
            "web_sources": [],
        }
        for ev in self.stream_chat(**kwargs):
            if ev["type"] == "delta":
                chunks.append(ev["text"])
            elif ev["type"] == "done":
                final_meta = ev
        return {
            "reply": "".join(chunks).strip(),
            "mode": final_meta["mode"],
            "used_web_search": final_meta["used_web_search"],
            "exhibits": final_meta["exhibits"],
            "web_sources": final_meta["web_sources"],
        }

    def _format_history(self, history: list[dict[str, str]]) -> str:
        if not history:
            return ""
        recent = history[-6:]
        lines = ["LỊCH SỬ TRÒ CHUYỆN GẦN ĐÂY:"]
        for idx, turn in enumerate(recent):
            role = "Du khách" if turn.get("role") == "user" else "Hướng dẫn viên"
            # Preserve more detail for the 2 most recent turns so follow-ups stay razor sharp
            cap = 950 if idx >= len(recent) - 2 else 320
            txt = (turn.get("content") or "").strip()[:cap]
            if txt:
                lines.append(f"- {role}: {txt}")
        return "\n".join(lines) + "\n\n"

    def _pick_cited_exhibits(
        self,
        reply_text: str,
        candidates: list[dict[str, Any]],
        max_items: int = 3,
    ) -> list[dict[str, Any]]:
        """Only surface exhibit cards genuinely referenced in the answer (prevents unrelated cards)."""
        if not candidates:
            return []
        stopwords = {
            "chung", "nhung", "duoc", "trong", "nguoi", "chien", "tranh", "viet", "nam",
            "hien", "vat", "cua", "cac", "mot", "cho", "khi", "sau", "truoc", "gia", "mat",
            "the", "and", "for", "with", "from", "war", "vietnam",
        }
        norm_reply = normalize_text(reply_text)
        matched: list[dict[str, Any]] = []
        for ex in candidates:
            title_norm = normalize_text(ex.get("title_vi", ""))[:50]
            id_norm = normalize_text(ex.get("id", ""))
            title_words = [w for w in title_norm.split() if len(w) >= 2 and w not in stopwords][:5]
            hit_words = sum(1 for w in title_words if w in norm_reply)
            if (id_norm and id_norm in norm_reply) or (title_words and hit_words >= max(2, (len(title_words) + 1) // 2)):
                matched.append(ex)
        if not matched:
            return candidates[:2]
        return matched[:max_items]

    def _serialize_exhibit_card(self, ex: dict[str, Any]) -> dict[str, Any]:
        img_url = f"/data/{ex['images'][0]}" if ex.get("images") else None
        snippet = ex.get("content", "").replace("\n", " ").strip()
        if len(snippet) > 160:
            snippet = snippet[:157].rstrip() + "..."
        return {
            "id": ex["id"],
            "floor_code": ex["floor_code"],
            "floor_vi": ex["floor_vi"],
            "floor_en": ex["floor_en"],
            "title_vi": ex["title_vi"],
            "title_en": ex.get("title_en", ""),
            "snippet": snippet,
            "image_url": img_url,
        }
