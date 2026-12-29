"""FastAPI server for the War Remnants Museum AI Tour Guide Web App.

Production features:
- `PUBLIC_MODE=true`: hides API key settings in UI and locks `/api/settings` (403).
- Lightweight per-IP rate limiting (`RATE_LIMIT_PER_MIN`, default 20/min).
- Real-time NDJSON streaming (`/api/chat/stream`) + non-streaming `/api/chat`.
- Serves optimized museum images (`/data`) and dark minimalist web UI (`/static`).
"""
from __future__ import annotations

import collections
import json
import os
import pathlib
import time
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from core.gemini_guide import DEFAULT_MODEL, MuseumTourGuide
from core.retriever import MuseumKnowledgeBase

BASE_DIR = pathlib.Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
STATIC_DIR = BASE_DIR / "static"
ENV_PATH = BASE_DIR / ".env"

load_dotenv(ENV_PATH)

PUBLIC_MODE = os.getenv("PUBLIC_MODE", "false").strip().lower() in {"1", "true", "yes"}
RATE_LIMIT_PER_MIN = int(os.getenv("RATE_LIMIT_PER_MIN", "20"))
_rate_buckets: dict[str, collections.deque[float]] = collections.defaultdict(collections.deque)

FAVICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
    'stroke="#d4b483" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
    '<rect width="24" height="24" rx="5" fill="#0a0a0b" stroke="none"/>'
    '<path d="M4 19h16M5 16h14M7 16V9M10.5 16V9M13.5 16V9M17 16V9M4 9l8-4 8 4"/>'
    "</svg>"
)

app = FastAPI(
    title="Hướng dẫn viên Bảo tàng Chứng tích Chiến tranh — Gemini AI",
    version="1.2.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

kb = MuseumKnowledgeBase(DATA_DIR / "exhibits.json")
guide = MuseumTourGuide(kb, DATA_DIR)

app.mount("/data", StaticFiles(directory=str(DATA_DIR)), name="data")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _check_rate_limit(request: Request) -> None:
    if RATE_LIMIT_PER_MIN <= 0:
        return
    ip = (
        request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        or (request.client.host if request.client else "unknown")
    )
    now = time.monotonic()
    q = _rate_buckets[ip]
    while q and now - q[0] > 60.0:
        q.popleft()
    if len(q) >= RATE_LIMIT_PER_MIN:
        raise HTTPException(
            status_code=429,
            detail="Bạn đang hỏi khá nhanh. Vui lòng đợi vài giây rồi thử lại nhé.",
        )
    q.append(now)


class SettingsPayload(BaseModel):
    api_key: str | None = None
    model: str | None = None
    save_to_env: bool = True


@app.get("/")
def serve_home() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/favicon.ico")
def serve_favicon() -> Response:
    return Response(content=FAVICON_SVG, media_type="image/svg+xml")


@app.get("/healthz")
def healthz() -> dict[str, bool]:
    """Ultra-lightweight health check for Render and UptimeRobot keep-alive pings."""
    return {"ok": True}


@app.get("/api/health")
def health() -> dict[str, Any]:
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    has_key = bool(api_key and api_key != "your_gemini_api_key_here")
    return {
        "status": "ok",
        "has_api_key": has_key,
        "public_mode": PUBLIC_MODE,
        "model": os.getenv("GEMINI_MODEL", DEFAULT_MODEL),
        "stats": kb.stats(),
    }


@app.post("/api/settings")
def update_settings(payload: SettingsPayload) -> dict[str, Any]:
    """Allow local user to configure GEMINI_API_KEY & model; locked when PUBLIC_MODE=true."""
    if PUBLIC_MODE:
        raise HTTPException(
            status_code=403,
            detail="Trang đang ở chế độ công khai (PUBLIC_MODE), không cho phép chỉnh sửa API Key.",
        )

    new_key = (payload.api_key or "").strip()
    new_model = (payload.model or "").strip()

    if new_key:
        os.environ["GEMINI_API_KEY"] = new_key
    if new_model:
        os.environ["GEMINI_MODEL"] = new_model

    if payload.save_to_env and (new_key or new_model):
        env_lines: dict[str, str] = {}
        if ENV_PATH.exists():
            for ln in ENV_PATH.read_text(encoding="utf-8").splitlines():
                ln_s = ln.strip()
                if ln_s and not ln_s.startswith("#") and "=" in ln_s:
                    k, v = ln_s.split("=", 1)
                    env_lines[k.strip()] = v.strip()
        if new_key:
            env_lines["GEMINI_API_KEY"] = new_key
        if new_model:
            env_lines["GEMINI_MODEL"] = new_model
        env_lines.setdefault("GEMINI_MODEL", os.getenv("GEMINI_MODEL", DEFAULT_MODEL))
        env_lines.setdefault("PORT", os.getenv("PORT", "8000"))
        content = "\n".join(f"{k}={v}" for k, v in env_lines.items()) + "\n"
        ENV_PATH.write_text(content, encoding="utf-8")

    return {
        "ok": True,
        "has_api_key": bool(
            (os.getenv("GEMINI_API_KEY") or "").strip()
            and os.getenv("GEMINI_API_KEY") != "your_gemini_api_key_here"
        ),
        "model": os.getenv("GEMINI_MODEL", DEFAULT_MODEL),
    }


@app.get("/api/exhibits")
def list_exhibits(
    floor: str = Query("all"),
    q: str = Query(""),
    limit: int = Query(30, ge=1, le=200),
) -> dict[str, Any]:
    if q.strip():
        items = kb.search(q, floor_code=floor, top_k=limit)
    elif floor and floor != "all":
        items = [ex for ex in kb.exhibits if ex["floor_code"] == floor][:limit]
    else:
        items = kb.exhibits[:limit]

    return {
        "total": len(items),
        "items": [guide._serialize_exhibit_card(ex) for ex in items],
    }


@app.get("/api/exhibits/{exhibit_id}")
def get_exhibit_detail(exhibit_id: str) -> dict[str, Any]:
    ex = kb.by_id.get(exhibit_id.upper())
    if not ex:
        raise HTTPException(status_code=404, detail="Không tìm thấy hiện vật.")
    return {
        **ex,
        "image_urls": [f"/data/{rel}" for rel in ex.get("images", [])],
    }


def _friendly_error(exc: Exception) -> tuple[int, str]:
    err_msg = str(exc)
    if isinstance(exc, ValueError):
        return 400, err_msg
    if "API_KEY_INVALID" in err_msg or "API key not valid" in err_msg:
        return 401, "Gemini API Key không hợp lệ."
    if "429" in err_msg or "RESOURCE_EXHAUSTED" in err_msg:
        return 429, "Hệ thống đang có nhiều lượt hỏi cùng lúc. Vui lòng đợi 15–30 giây rồi thử lại nhé."
    if "503" in err_msg or "UNAVAILABLE" in err_msg:
        return 503, "Máy chủ Gemini đang quá tải tạm thời. Vui lòng thử lại sau vài giây."
    return 500, f"Lỗi gọi Gemini API: {err_msg[:260]}"


@app.post("/api/chat/stream")
async def chat_stream_endpoint(
    request: Request,
    message: str = Form(""),
    history: str = Form("[]"),
    floor_code: str = Form("all"),
    language: str = Form("auto"),
    allow_web_search: bool = Form(True),
    force_web_search: bool = Form(False),
    image: UploadFile | None = File(None),
) -> StreamingResponse:
    _check_rate_limit(request)
    if not message.strip() and image is None:
        raise HTTPException(status_code=400, detail="Vui lòng nhập câu hỏi hoặc gửi hình ảnh.")

    try:
        parsed_history = json.loads(history) if history else []
        if not isinstance(parsed_history, list):
            parsed_history = []
    except Exception:
        parsed_history = []

    image_bytes: bytes | None = None
    if image is not None:
        image_bytes = await image.read()
        if len(image_bytes) > 15 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="Ảnh vượt quá 15MB. Vui lòng chọn ảnh nhẹ hơn.")

    def event_stream():
        try:
            for ev in guide.stream_chat(
                message=message,
                history=parsed_history,
                floor_code=floor_code,
                language=language,
                allow_web_search=allow_web_search,
                force_web_search=force_web_search,
                image_bytes=image_bytes,
            ):
                yield json.dumps(ev, ensure_ascii=False) + "\n"
        except Exception as exc:
            status_code, detail = _friendly_error(exc)
            yield json.dumps({"type": "error", "status": status_code, "detail": detail}, ensure_ascii=False) + "\n"

    return StreamingResponse(event_stream(), media_type="application/x-ndjson")


@app.post("/api/chat")
def chat_endpoint(
    request: Request,
    message: str = Form(""),
    history: str = Form("[]"),
    floor_code: str = Form("all"),
    language: str = Form("auto"),
    allow_web_search: bool = Form(True),
    force_web_search: bool = Form(False),
    image: UploadFile | None = File(None),
) -> JSONResponse:
    _check_rate_limit(request)
    if not message.strip() and image is None:
        raise HTTPException(status_code=400, detail="Vui lòng nhập câu hỏi hoặc gửi hình ảnh.")

    try:
        parsed_history = json.loads(history) if history else []
        if not isinstance(parsed_history, list):
            parsed_history = []
    except Exception:
        parsed_history = []

    image_bytes: bytes | None = None
    if image is not None:
        image_bytes = image.file.read()
        if len(image_bytes) > 15 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="Ảnh vượt quá 15MB. Vui lòng chọn ảnh nhẹ hơn.")

    try:
        result = guide.chat(
            message=message,
            history=parsed_history,
            floor_code=floor_code,
            language=language,
            allow_web_search=allow_web_search,
            force_web_search=force_web_search,
            image_bytes=image_bytes,
        )
        return JSONResponse(result)
    except Exception as exc:
        code, detail = _friendly_error(exc)
        raise HTTPException(status_code=code, detail=detail)


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    uvicorn.run("app:app", host="0.0.0.0", port=port, reload=False)
