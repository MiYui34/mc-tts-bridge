"""Load and persist application configuration."""

from __future__ import annotations

import asyncio
import copy
import json
import os
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.json"
EXAMPLE_PATH = BASE_DIR / "config.example.json"

_lock = asyncio.Lock()
_config: dict[str, Any] = {}


def _apply_env_overrides(cfg: dict[str, Any]) -> dict[str, Any]:
    """Environment variables take precedence over config.json secrets."""
    data = copy.deepcopy(cfg)

    api_key = os.environ.get("API_KEY") or os.environ.get("MC_TTS_API_KEY")
    if api_key:
        data["api_key"] = api_key

    oopz = data.setdefault("oopz", {})
    if os.environ.get("OOPZ_LOGIN_PHONE"):
        oopz["login_phone"] = os.environ["OOPZ_LOGIN_PHONE"]
    if os.environ.get("OOPZ_LOGIN_PASSWORD"):
        oopz["login_password"] = os.environ["OOPZ_LOGIN_PASSWORD"]
    if os.environ.get("OOPZ_SERVER_ID"):
        oopz["server_id"] = os.environ["OOPZ_SERVER_ID"]
    if os.environ.get("OOPZ_VOICE_CHANNEL_ID"):
        oopz["voice_channel_id"] = os.environ["OOPZ_VOICE_CHANNEL_ID"]

    creds = oopz.setdefault("credentials", {})
    for env_key, field in (
        ("OOPZ_DEVICE_ID", "device_id"),
        ("OOPZ_PERSON_UID", "person_uid"),
        ("OOPZ_JWT_TOKEN", "jwt_token"),
        ("OOPZ_PRIVATE_KEY", "private_key"),
    ):
        if os.environ.get(env_key):
            creds[field] = os.environ[env_key]

    tts = data.setdefault("tts_api_config", {})
    if os.environ.get("TTS_USER_EMAIL"):
        tts["user_email"] = os.environ["TTS_USER_EMAIL"]
    if os.environ.get("TTS_USER_PASS"):
        tts["user_pass"] = os.environ["TTS_USER_PASS"]

    return data


def _default_config() -> dict[str, Any]:
    if EXAMPLE_PATH.exists():
        with EXAMPLE_PATH.open("r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "api_key": "change-me",
        "oopz": {
            "login_phone": "",
            "login_password": "",
            "credentials": {
                "device_id": "",
                "person_uid": "",
                "jwt_token": "",
                "private_key": "",
            },
            "server_id": "",
            "voice_channel_id": "",
        },
        "tts_api_config": {
            "url": "https://ttspro.cn/getSpeek.php",
            "user_email": "",
            "user_pass": "",
            "voice": "zh-CN-YunyangNeural",
            "locale": "zh-CN",
            "style": "",
            "role": "",
            "style_degree": "",
            "rate": "0%",
            "pitch": "0%",
            "volume": "default",
            "kbitrate": "audio-16khz-32kbitrate-mono-mp3",
            "output_format": "binary",
            "timeout_sec": 30,
        },
        "speaker_aliases": {},
        "limits": {
            "max_chars": 100,
            "dedupe_window_sec": 5,
            "max_retries": 1,
            "queue_log_size": 50,
            "max_queue_size": 100,
            "prefetch_tts": true,
            "inter_message_gap_sec": 0.08,
            "playback_poll_sec": 0.12,
            "playback_tail_sec": 1.2
        },
    }


def load_config(path: Path | None = None) -> dict[str, Any]:
    global _config
    cfg_path = path or CONFIG_PATH
    if not cfg_path.exists():
        raw = _default_config()
        cfg_path.write_text(
            json.dumps(raw, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    else:
        with cfg_path.open("r", encoding="utf-8") as f:
            raw = json.load(f)
    _config = _apply_env_overrides(raw)
    return _config


def get_config() -> dict[str, Any]:
    if not _config:
        return load_config()
    return _config


def get_aliases() -> dict[str, str]:
    aliases = get_config().get("speaker_aliases") or {}
    return {str(k): str(v) for k, v in aliases.items()}


def public_config_view() -> dict[str, Any]:
    """Return config safe for GET /api/config (secrets redacted)."""
    from tts_client import PRESET_KBITRATES, PRESET_ROLES, PRESET_STYLES, PRESET_VOICES

    cfg = get_config()
    oopz = cfg.get("oopz") or {}
    creds = oopz.get("credentials") or {}
    tts = cfg.get("tts_api_config") or {}
    return {
        "speaker_aliases": get_aliases(),
        "limits": cfg.get("limits") or {},
        "oopz": {
            "server_id": oopz.get("server_id") or "",
            "voice_channel_id": oopz.get("voice_channel_id") or "",
            "has_login_phone": bool(oopz.get("login_phone")),
            "has_credentials": all(
                bool(creds.get(k))
                for k in ("device_id", "person_uid", "jwt_token", "private_key")
            ),
        },
        "tts_api_config": {
            "url": tts.get("url") or "",
            "voice": tts.get("voice") or "",
            "locale": tts.get("locale") or "zh-CN",
            "style": tts.get("style") or "",
            "role": tts.get("role") or "",
            "style_degree": tts.get("style_degree") or "",
            "rate": tts.get("rate") or "0%",
            "pitch": tts.get("pitch") or "0%",
            "volume": tts.get("volume") or "default",
            "kbitrate": tts.get("kbitrate") or "",
            "output_format": tts.get("output_format") or "binary",
            "has_account": bool(tts.get("user_email") and tts.get("user_pass")),
        },
        "tts_presets": {
            "voices": PRESET_VOICES,
            "styles": PRESET_STYLES,
            "roles": PRESET_ROLES,
            "kbitrates": PRESET_KBITRATES,
        },
    }


def _read_disk() -> dict[str, Any]:
    if CONFIG_PATH.exists():
        with CONFIG_PATH.open("r", encoding="utf-8") as f:
            return json.load(f)
    return _default_config()


def _write_disk(disk: dict[str, Any]) -> None:
    global _config
    payload = json.dumps(disk, ensure_ascii=False, indent=2) + "\n"
    tmp_path = CONFIG_PATH.with_suffix(".json.tmp")
    tmp_path.write_text(payload, encoding="utf-8")
    tmp_path.replace(CONFIG_PATH)
    _config = _apply_env_overrides(disk)


async def update_aliases(aliases: dict[str, str]) -> dict[str, str]:
    """Hot-update speaker_aliases only and persist to disk."""
    cleaned = {str(k).strip(): str(v).strip() for k, v in aliases.items() if str(k).strip()}
    async with _lock:
        disk = _read_disk()
        disk["speaker_aliases"] = cleaned
        _write_disk(disk)
        return get_aliases()


async def upsert_alias(player_name: str, alias: str) -> dict[str, str]:
    """Merge one player → display-name mapping into speaker_aliases."""
    key = str(player_name or "").strip()
    value = str(alias or "").strip()
    if not key:
        raise ValueError("player_name required")
    if not value:
        raise ValueError("alias required")
    async with _lock:
        disk = _read_disk()
        aliases = dict(disk.get("speaker_aliases") or {})
        aliases[key] = value
        disk["speaker_aliases"] = aliases
        _write_disk(disk)
        return get_aliases()


async def update_tts_voice(settings: dict[str, Any]) -> dict[str, str]:
    """Hot-update non-secret TTS voice params and persist to disk."""
    from tts_client import VOICE_SETTING_KEYS, normalize_voice_settings

    cleaned = normalize_voice_settings(settings)
    async with _lock:
        disk = _read_disk()
        tts = disk.setdefault("tts_api_config", {})
        for key in VOICE_SETTING_KEYS:
            tts[key] = cleaned[key]
        _write_disk(disk)
        # Return from live config (env overrides still apply for secrets only)
        live = get_config().get("tts_api_config") or {}
        return normalize_voice_settings(live)
