"""MC-TTS-Bridge FastAPI entry: routes, queue worker, lifespan."""

from __future__ import annotations

import asyncio
import logging
import os
import uuid
from collections import deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from auth import api_key_is_weak, require_api_key
from bot_client import BotClient
from config_store import (
    BASE_DIR,
    get_aliases,
    get_config,
    load_config,
    public_config_view,
    update_aliases,
    update_tts_voice,
    upsert_alias,
)
from text_pipeline import TextPipeline
from tts_client import TTSClient, normalize_voice_settings
from util import enqueue, ffmpeg_available

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("mc-tts-bridge")

TEMPLATES = Jinja2Templates(directory=str(BASE_DIR / "templates"))
TEMP_AUDIO_DIR = BASE_DIR / "temp_audio"

_logs: deque[dict[str, str]] = deque(maxlen=50)
_queue: asyncio.Queue[dict[str, Any]] | None = None
_worker_task: asyncio.Task | None = None
_worker_busy = False
_worker_stop: asyncio.Event | None = None
_pipeline: TextPipeline | None = None
_tts: TTSClient | None = None
_bot: BotClient | None = None
_mock_mode = False
_ffmpeg_ok = False


def append_log(level: str, message: str) -> None:
    entry = {
        "time": datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S"),
        "level": level.upper(),
        "message": message,
    }
    _logs.appendleft(entry)
    getattr(logger, level.lower(), logger.info)(message)


def _speak_name(name: str) -> str:
    """TTS-friendly display name (works even if older text_pipeline lacks speak_name)."""
    fn = getattr(TextPipeline, "speak_name", None)
    if callable(fn):
        return str(fn(name))
    spoken = (name or "").replace("_", " ")
    spoken = " ".join(spoken.split()).strip()
    return spoken or "未知玩家"


class ChatIn(BaseModel):
    player_name: str = Field(..., min_length=1, max_length=64)
    message: str = Field(..., min_length=1, max_length=2000)


class BroadcastIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)


class AliasIn(BaseModel):
    player_name: str = Field(..., min_length=1, max_length=64)
    alias: str = Field(..., min_length=1, max_length=64)


class ConfigUpdateIn(BaseModel):
    speaker_aliases: dict[str, str] | None = None
    tts_voice: dict[str, str] | None = None


async def _synthesize_item(item: dict[str, Any]) -> Path | None:
    """Synthesize TTS to a temp file. Returns None in mock mode (no file)."""
    assert _tts is not None
    text = item["text"]
    source = item.get("source", "unknown")
    max_retries = int((get_config().get("limits") or {}).get("max_retries", 1))
    attempt = 0

    if _mock_mode or not _tts.configured:
        append_log("warning", "TTS mock mode (no credentials or MOCK_TTS=1)")
        await asyncio.sleep(0.3)
        return None

    while attempt <= max_retries:
        audio_path = TEMP_AUDIO_DIR / f"{uuid.uuid4().hex}.mp3"
        try:
            append_log("info", f"TTS start ({source}): {text[:80]}")
            await _tts.synthesize_to_file(text, audio_path)
            append_log("info", f"TTS ok -> {audio_path.name}")
            return audio_path
        except Exception as exc:
            attempt += 1
            try:
                if audio_path.exists():
                    audio_path.unlink()
            except OSError:
                pass
            append_log("error", f"TTS attempt {attempt} failed: {exc}")
            if attempt <= max_retries:
                await asyncio.sleep(0.3)
                continue
            append_log("error", f"Dropping message after TTS retries: {text[:60]}")
            return None
    return None


def _unlink_quiet(path: Path | None) -> None:
    if path is None:
        return
    try:
        if path.exists():
            path.unlink()
    except OSError:
        append_log("warning", f"Failed to delete temp file {path.name}")


async def _play_item(item: dict[str, Any], audio_path: Path | None) -> None:
    global _worker_busy
    assert _bot is not None
    text = item["text"]
    source = item.get("source", "unknown")
    _worker_busy = True
    try:
        if audio_path is None:
            # Mock / failed synth: brief pause so queue still advances.
            await asyncio.sleep(0.4)
            append_log("info", f"Mock play done: {text[:60]}")
            return
        await _bot.play_file(audio_path)
        append_log("info", f"Play done ({source}): {text[:60]}")
    finally:
        _worker_busy = False
        _unlink_quiet(audio_path)


async def _prefetch_while_playing(play_task: asyncio.Task[None]) -> dict[str, Any] | None:
    """While current audio plays, pull next queue item and synthesize it."""
    assert _queue is not None
    limits = get_config().get("limits") or {}
    if not bool(limits.get("prefetch_tts", True)):
        return None

    while not play_task.done():
        try:
            nxt = _queue.get_nowait()
        except asyncio.QueueEmpty:
            await asyncio.sleep(0.05)
            continue
        path = await _synthesize_item(nxt)
        if path is None and not (_mock_mode or (_tts is not None and not _tts.configured)):
            # Synth failed for real TTS — drop this item, keep trying for another.
            _queue.task_done()
            continue
        return {"item": nxt, "path": path}
    return None


async def queue_worker() -> None:
    assert _queue is not None
    assert _worker_stop is not None
    append_log("info", "Queue worker started (prefetch enabled)")
    prefetched: dict[str, Any] | None = None

    while not _worker_stop.is_set():
        try:
            if prefetched is not None:
                item = prefetched["item"]
                audio_path = prefetched.get("path")
                prefetched = None
            else:
                try:
                    item = await asyncio.wait_for(_queue.get(), timeout=0.5)
                except asyncio.TimeoutError:
                    continue
                audio_path = await _synthesize_item(item)

            play_task = asyncio.create_task(
                _play_item(item, audio_path), name="tts_play"
            )
            pref_task = asyncio.create_task(
                _prefetch_while_playing(play_task), name="tts_prefetch"
            )
            try:
                await play_task
            except Exception as exc:
                append_log("error", f"Play failed: {exc}")
            try:
                prefetched = await pref_task
            except Exception as exc:
                append_log("error", f"Prefetch failed: {exc}")
                prefetched = None
            finally:
                _queue.task_done()
        except asyncio.CancelledError:
            if prefetched is not None:
                _unlink_quiet(prefetched.get("path"))
            break
        except Exception as exc:
            append_log("error", f"Worker unexpected error: {exc}")
            try:
                _queue.task_done()
            except Exception:
                pass

    if prefetched is not None:
        _unlink_quiet(prefetched.get("path"))
        try:
            _queue.task_done()
        except Exception:
            pass
    append_log("info", "Queue worker stopped")


async def _enqueue_or_reject(item: dict[str, Any]) -> dict[str, Any]:
    assert _queue is not None
    ok = await enqueue(_queue, item)
    if not ok:
        append_log("warning", f"Queue full, reject ({item.get('source')})")
        raise HTTPException(status_code=503, detail="queue full, try again later")
    return {"ok": True, "queued": True, "queue_size": _queue.qsize()}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global _queue, _worker_task, _pipeline, _tts, _bot, _logs, _mock_mode, _ffmpeg_ok
    global _worker_stop

    load_config()
    cfg = get_config()
    limits = cfg.get("limits") or {}
    log_size = int(limits.get("queue_log_size") or 50)
    max_queue = int(limits.get("max_queue_size") or 100)
    _logs = deque(maxlen=log_size)
    _worker_stop = asyncio.Event()

    TEMP_AUDIO_DIR.mkdir(parents=True, exist_ok=True)

    if api_key_is_weak(str(cfg.get("api_key") or "")):
        append_log(
            "error",
            "api_key is insecure (empty / too short / still 'change-me') — "
            "write APIs will reject until you set a strong key and restart",
        )

    _mock_mode = os.environ.get("MOCK_TTS", "").strip().lower() in ("1", "true", "yes")
    _ffmpeg_ok = ffmpeg_available()
    if _ffmpeg_ok:
        append_log("info", "FFmpeg detected on PATH")
    else:
        append_log(
            "warning",
            "FFmpeg not found on PATH — OOPZ voice playback may fail",
        )

    _pipeline = TextPipeline(
        get_aliases=get_aliases,
        max_chars=int(limits.get("max_chars") or 100),
        dedupe_window_sec=float(limits.get("dedupe_window_sec") or 5),
    )
    _tts = TTSClient(cfg.get("tts_api_config") or {})
    _queue = asyncio.Queue(maxsize=max(1, max_queue))
    _bot = BotClient(cfg.get("oopz") or {}, append_log=append_log)

    _worker_stop.clear()
    _worker_task = asyncio.create_task(queue_worker(), name="tts_queue_worker")
    append_log("info", f"Backend starting (queue_max={max_queue})")

    try:
        await _bot.start()
    except Exception as exc:
        append_log("warning", f"OOPZ bot start deferred/failed: {exc}")

    yield

    append_log("info", "Backend shutting down")
    if _worker_stop is not None:
        _worker_stop.set()
    if _queue is not None:
        try:
            await asyncio.wait_for(_queue.join(), timeout=30)
        except asyncio.TimeoutError:
            append_log("warning", "Queue drain timed out during shutdown")
    if _worker_task is not None:
        _worker_task.cancel()
        try:
            await _worker_task
        except (asyncio.CancelledError, Exception):
            pass
    if _bot is not None:
        await _bot.stop()
    if _tts is not None:
        try:
            await _tts.aclose()
        except Exception:
            pass


# Docs off by default on public hosts; set ENABLE_DOCS=1 for local debugging.
_enable_docs = os.environ.get("ENABLE_DOCS", "").strip().lower() in ("1", "true", "yes")
app = FastAPI(
    title="MC-TTS-Bridge",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if _enable_docs else None,
    redoc_url="/redoc" if _enable_docs else None,
    openapi_url="/openapi.json" if _enable_docs else None,
)


@app.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    return TEMPLATES.TemplateResponse(request, "index.html")


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    # Surface 422 causes in /api/logs (common when proxy drops POST body).
    raw = exc.body
    if isinstance(raw, bytes):
        preview = raw[:300].decode("utf-8", errors="replace")
    else:
        preview = repr(raw)[:300]
    append_log(
        "warning",
        f"HTTP 422 {request.method} {request.url.path} "
        f"errors={exc.errors()!r} body={preview!r}",
    )
    return JSONResponse(status_code=422, content={"detail": exc.errors()})


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    # Do not catch HTTPException here (Starlette has a dedicated handler).
    append_log("error", f"Unhandled {request.method} {request.url.path}: {exc!r}")
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": f"internal error: {type(exc).__name__}: {exc}"},
    )


@app.post("/api/chat")
async def api_chat(body: ChatIn, _: None = Depends(require_api_key)) -> dict[str, Any]:
    assert _pipeline is not None and _queue is not None
    name = (body.player_name or "").strip() or "未知玩家"
    cleaned = _pipeline.clean_message(body.message)
    if not cleaned:
        append_log("info", f"Chat dropped (empty after clean): {name}")
        return {"ok": True, "queued": False, "reason": "empty"}
    if _pipeline.is_duplicate(name, cleaned):
        append_log("info", f"Chat dropped (dedupe): {name}")
        return {"ok": True, "queued": False, "reason": "dedupe"}
    aliases = get_aliases()
    alias = aliases.get(name)
    if alias is None:
        lower_map = {str(k).lower(): v for k, v in aliases.items()}
        alias = lower_map.get(name.lower(), name)
    alias = str(alias).strip() or name
    spoken = f"{_speak_name(alias)}说：{cleaned}"
    result = await _enqueue_or_reject(
        {"text": spoken, "source": "chat", "player": name}
    )
    append_log("info", f"Queued chat: {spoken[:80]}")
    return result


@app.post("/api/broadcast")
async def api_broadcast(
    body: BroadcastIn, _: None = Depends(require_api_key)
) -> dict[str, Any]:
    assert _pipeline is not None and _queue is not None
    spoken = _pipeline.format_broadcast(body.text)
    if spoken is None:
        raise HTTPException(status_code=400, detail="empty broadcast text after cleaning")
    result = await _enqueue_or_reject({"text": spoken, "source": "broadcast"})
    append_log("info", f"Queued broadcast: {spoken[:80]}")
    return result


@app.post("/api/alias")
async def api_alias(body: AliasIn, _: None = Depends(require_api_key)) -> dict[str, Any]:
    """Upsert one speaker alias (used by Velocity /speak name)."""
    try:
        aliases = await upsert_alias(body.player_name, body.alias)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    append_log(
        "info",
        f"Alias upsert {body.player_name!r} → {body.alias!r} ({len(aliases)} total)",
    )
    return {"ok": True, "player_name": body.player_name.strip(), "alias": body.alias.strip(), "speaker_aliases": aliases}


@app.get("/api/status")
async def api_status(_: None = Depends(require_api_key)) -> dict[str, Any]:
    qsize = _queue.qsize() if _queue is not None else 0
    qmax = _queue.maxsize if _queue is not None else 0
    bot = _bot
    return {
        "ok": True,
        "queue_size": qsize,
        "queue_max": qmax,
        "worker_busy": _worker_busy,
        "bot_connected": bool(bot and bot.connected),
        "bot_in_voice": bool(bot and bot.in_voice),
        "bot_auth_ok": bool(bot and bot.auth_ok),
        "tts_configured": bool(_tts and _tts.configured),
        "ffmpeg_ok": _ffmpeg_ok,
        "mock_mode": _mock_mode,
    }


@app.get("/api/config")
async def api_get_config(_: None = Depends(require_api_key)) -> dict[str, Any]:
    return {"ok": True, **public_config_view()}


@app.post("/api/config")
async def api_post_config(
    body: ConfigUpdateIn, _: None = Depends(require_api_key)
) -> dict[str, Any]:
    if body.speaker_aliases is None and body.tts_voice is None:
        raise HTTPException(
            status_code=400,
            detail="provide speaker_aliases and/or tts_voice",
        )

    result: dict[str, Any] = {"ok": True}

    if body.speaker_aliases is not None:
        aliases = await update_aliases(body.speaker_aliases)
        append_log("info", f"Aliases updated ({len(aliases)} entries)")
        result["speaker_aliases"] = aliases
    else:
        result["speaker_aliases"] = get_aliases()

    if body.tts_voice is not None:
        voice = await update_tts_voice(body.tts_voice)
        if _tts is not None:
            merged = {**(get_config().get("tts_api_config") or {}), **voice}
            _tts.apply_voice_settings(merged)
        append_log(
            "info",
            f"TTS voice updated: {voice.get('voice')} style={voice.get('style') or '-'} "
            f"role={voice.get('role') or '-'}",
        )
        result["tts_voice"] = voice
    else:
        result["tts_voice"] = normalize_voice_settings(
            get_config().get("tts_api_config") or {}
        )

    return result


@app.get("/api/logs")
async def api_logs(_: None = Depends(require_api_key)) -> dict[str, Any]:
    return {"ok": True, "logs": list(_logs)}


if __name__ == "__main__":
    import uvicorn

    # Loopback by default — public access should go through Nginx/BaoTa reverse proxy.
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=False)
