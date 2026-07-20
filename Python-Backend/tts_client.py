"""ttspro.cn async TTS client with Azure SSML voice options."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from xml.sax.saxutils import escape

import httpx

logger = logging.getLogger(__name__)

MAX_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MiB
ALLOWED_AUDIO_HOSTS = frozenset(
    {
        "ttspro.cn",
        "www.ttspro.cn",
        "speech.platform.bing.com",
    }
)
ALLOWED_AUDIO_HOST_SUFFIXES = (
    ".ttspro.cn",
    ".blob.core.windows.net",
    ".azureedge.net",
    ".microsoft.com",
)

# Common zh-CN Neural voices (ttspro / Azure). Users may type any voice name.
PRESET_VOICES = [
    {"id": "zh-CN-YunyangNeural", "label": "云扬（男·新闻）"},
    {"id": "zh-CN-YunxiNeural", "label": "云希（男·活泼）"},
    {"id": "zh-CN-YunjianNeural", "label": "云健（男·运动）"},
    {"id": "zh-CN-YunxiaNeural", "label": "云夏（男·少年）"},
    {"id": "zh-CN-XiaoxiaoNeural", "label": "晓晓（女·全能）"},
    {"id": "zh-CN-XiaoyiNeural", "label": "晓伊（女）"},
    {"id": "zh-CN-XiaochenNeural", "label": "晓辰（女）"},
    {"id": "zh-CN-XiaohanNeural", "label": "晓涵（女）"},
    {"id": "zh-CN-XiaomengNeural", "label": "晓梦（女）"},
    {"id": "zh-CN-XiaomoNeural", "label": "晓墨（女·多角色）"},
    {"id": "zh-CN-XiaoqiuNeural", "label": "晓秋（女）"},
    {"id": "zh-CN-XiaoruiNeural", "label": "晓睿（女）"},
    {"id": "zh-CN-XiaoshuangNeural", "label": "晓双（女·儿童）"},
    {"id": "zh-CN-XiaoxuanNeural", "label": "晓萱（女）"},
    {"id": "zh-CN-XiaoyanNeural", "label": "晓颜（女）"},
    {"id": "zh-CN-XiaoyouNeural", "label": "晓悠（女·儿童）"},
    {"id": "zh-CN-XiaozhenNeural", "label": "晓甄（女）"},
]

PRESET_STYLES = [
    "",
    "general",
    "calm",
    "cheerful",
    "serious",
    "gentle",
    "friendly",
    "affectionate",
    "angry",
    "sad",
    "fearful",
    "embarrassed",
    "whispering",
    "newscast",
    "customerservice",
    "assistant",
    "chat",
    "narration-relaxed",
    "lyrical",
]

PRESET_ROLES = [
    "",
    "Girl",
    "Boy",
    "YoungAdultFemale",
    "YoungAdultMale",
    "OlderAdultFemale",
    "OlderAdultMale",
    "SeniorFemale",
    "SeniorMale",
]

PRESET_KBITRATES = [
    "audio-16khz-32kbitrate-mono-mp3",
    "audio-16khz-128kbitrate-mono-mp3",
    "audio-24khz-160kbitrate-mono-mp3",
    "audio-48khz-192kbitrate-mono-mp3",
]

VOICE_SETTING_KEYS = (
    "voice",
    "locale",
    "style",
    "role",
    "style_degree",
    "rate",
    "pitch",
    "volume",
    "kbitrate",
)


def normalize_voice_settings(raw: dict[str, Any] | None) -> dict[str, str]:
    raw = raw or {}
    return {
        "voice": str(raw.get("voice") or "zh-CN-YunyangNeural").strip() or "zh-CN-YunyangNeural",
        "locale": str(raw.get("locale") or "zh-CN").strip() or "zh-CN",
        "style": str(raw.get("style") or "").strip(),
        "role": str(raw.get("role") or "").strip(),
        "style_degree": str(raw.get("style_degree") or "").strip(),
        "rate": str(raw.get("rate") or "0%").strip() or "0%",
        "pitch": str(raw.get("pitch") or "0%").strip() or "0%",
        "volume": str(raw.get("volume") or "default").strip() or "default",
        "kbitrate": str(raw.get("kbitrate") or "audio-16khz-32kbitrate-mono-mp3").strip()
        or "audio-16khz-32kbitrate-mono-mp3",
    }


def _attr_escape(value: str) -> str:
    """Escape text for use inside double-quoted XML attributes."""
    return escape(value, {'"': "&quot;", "'": "&apos;"})


def _is_allowed_audio_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except Exception:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").lower()
    if not host:
        return False
    if host in ALLOWED_AUDIO_HOSTS:
        return True
    return any(host.endswith(suffix) for suffix in ALLOWED_AUDIO_HOST_SUFFIXES)


def build_ssml(text: str, settings: dict[str, Any] | None = None) -> str:
    """Build Azure SSML for ttspro.cn (see https://ttspro.cn/35.html / TTS page)."""
    s = normalize_voice_settings(settings)
    safe = escape(text)
    voice_name = _attr_escape(s["voice"])
    locale = _attr_escape(s["locale"])

    inner = safe

    # Prosody: rate / pitch / volume (Azure relative percentages or keywords)
    prosody_attrs: list[str] = []
    if s["rate"] and s["rate"] not in ("0%", "0", "default", "+0%"):
        prosody_attrs.append(f'rate="{_attr_escape(s["rate"])}"')
    if s["pitch"] and s["pitch"] not in ("0%", "0", "default", "+0%"):
        prosody_attrs.append(f'pitch="{_attr_escape(s["pitch"])}"')
    if s["volume"] and s["volume"] not in ("", "default", "0"):
        prosody_attrs.append(f'volume="{_attr_escape(s["volume"])}"')
    if prosody_attrs:
        inner = f"<prosody {' '.join(prosody_attrs)}>{inner}</prosody>"

    # mstts:express-as for style / role (supported by many zh-CN Neural voices)
    if s["style"] or s["role"]:
        attrs: list[str] = []
        if s["style"]:
            attrs.append(f'style="{_attr_escape(s["style"])}"')
        if s["role"]:
            attrs.append(f'role="{_attr_escape(s["role"])}"')
        if s["style_degree"]:
            attrs.append(f'styledegree="{_attr_escape(s["style_degree"])}"')
        inner = f"<mstts:express-as {' '.join(attrs)}>{inner}</mstts:express-as>"

    return (
        '<speak version="1.0" '
        'xmlns="http://www.w3.org/2001/10/synthesis" '
        'xmlns:mstts="https://www.w3.org/2001/mstts" '
        f'xml:lang="{locale}">'
        f'<voice name="{voice_name}">{inner}</voice>'
        "</speak>"
    )


class TTSClient:
    def __init__(self, config: dict[str, Any]) -> None:
        self.url = config.get("url") or "https://ttspro.cn/getSpeek.php"
        self.user_email = config.get("user_email") or ""
        self.user_pass = config.get("user_pass") or ""
        self.output_format = (config.get("output_format") or "binary").lower()
        self.timeout_sec = float(config.get("timeout_sec") or 30)
        self._client: httpx.AsyncClient | None = None
        self.apply_voice_settings(config)

    def apply_voice_settings(self, config: dict[str, Any]) -> None:
        voice = normalize_voice_settings(config)
        self.voice = voice["voice"]
        self.locale = voice["locale"]
        self.style = voice["style"]
        self.role = voice["role"]
        self.style_degree = voice["style_degree"]
        self.rate = voice["rate"]
        self.pitch = voice["pitch"]
        self.volume = voice["volume"]
        self.kbitrate = voice["kbitrate"]

    def voice_settings_dict(self) -> dict[str, str]:
        return normalize_voice_settings(
            {
                "voice": self.voice,
                "locale": self.locale,
                "style": self.style,
                "role": self.role,
                "style_degree": self.style_degree,
                "rate": self.rate,
                "pitch": self.pitch,
                "volume": self.volume,
                "kbitrate": self.kbitrate,
            }
        )

    @property
    def configured(self) -> bool:
        return bool(self.user_email and self.user_pass)

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.timeout_sec),
                follow_redirects=False,
                limits=httpx.Limits(max_connections=4, max_keepalive_connections=2),
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
        self._client = None

    async def synthesize_to_file(self, text: str, dest: Path) -> Path:
        if not self.configured:
            raise RuntimeError("TTS credentials not configured (user_email / user_pass)")
        if not text.strip():
            raise ValueError("empty TTS text")

        ssml = build_ssml(text, self.voice_settings_dict())
        form: dict[str, str] = {
            "user_email": self.user_email,
            "user_pass": self.user_pass,
            "type": "getSpeek",
            "kbitrate": self.kbitrate,
            "ssml": ssml,
        }
        if self.output_format == "url":
            form["output_format"] = "url"

        client = await self._get_client()
        resp = await client.post(self.url, data=form)
        if resp.status_code >= 400:
            snippet = resp.text[:200]
            raise RuntimeError(f"TTS HTTP {resp.status_code}: {snippet}")

        content_type = (resp.headers.get("content-type") or "").lower()
        body = resp.content

        if self.output_format == "url" or "application/json" in content_type or body[:1] in (b"{", b"["):
            text_body = resp.text.strip()
            audio_url = self._extract_url(text_body)
            if not audio_url:
                if text_body.startswith("http"):
                    audio_url = text_body.split()[0]
            if audio_url:
                if not _is_allowed_audio_url(audio_url):
                    raise RuntimeError(f"TTS refused non-allowlisted audio URL host: {audio_url[:120]}")
                audio_resp = await client.get(audio_url, follow_redirects=True)
                if audio_resp.status_code >= 400 or not audio_resp.content:
                    raise RuntimeError(f"TTS audio download failed: HTTP {audio_resp.status_code}")
                if len(audio_resp.content) > MAX_AUDIO_BYTES:
                    raise RuntimeError(
                        f"TTS audio too large ({len(audio_resp.content)} bytes > {MAX_AUDIO_BYTES})"
                    )
                final_url = str(audio_resp.url)
                if not _is_allowed_audio_url(final_url):
                    raise RuntimeError(f"TTS audio redirect left allowlist: {final_url[:120]}")
                dest.write_bytes(audio_resp.content)
                return dest

        if not body or len(body) < 64:
            raise RuntimeError(f"TTS returned empty/invalid audio: {resp.text[:200]}")

        if len(body) > MAX_AUDIO_BYTES:
            raise RuntimeError(f"TTS audio too large ({len(body)} bytes > {MAX_AUDIO_BYTES})")

        if body.lstrip().startswith((b"<", b"<!")):
            raise RuntimeError(f"TTS returned HTML error: {resp.text[:200]}")

        dest.write_bytes(body)
        return dest

    @staticmethod
    def _extract_url(text: str) -> str | None:
        import json

        try:
            data = json.loads(text)
        except Exception:
            return None
        if isinstance(data, str) and data.startswith("http"):
            return data
        if isinstance(data, dict):
            for key in ("url", "data", "audio", "path", "result"):
                val = data.get(key)
                if isinstance(val, str) and val.startswith("http"):
                    return val
                if isinstance(val, dict):
                    for k2 in ("url", "audio"):
                        v2 = val.get(k2)
                        if isinstance(v2, str) and v2.startswith("http"):
                            return v2
        return None
