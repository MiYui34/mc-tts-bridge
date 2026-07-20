"""Chat text cleaning, alias mapping, and spam dedupe."""

from __future__ import annotations

import re
import time
from typing import Callable

_COLOR_RE = re.compile(r"§.")
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
_WS_RE = re.compile(r"\s+")


class TextPipeline:
    def __init__(
        self,
        *,
        get_aliases: Callable[[], dict[str, str]],
        max_chars: int = 100,
        dedupe_window_sec: float = 5.0,
    ) -> None:
        self._get_aliases = get_aliases
        self.max_chars = max_chars
        self.dedupe_window_sec = dedupe_window_sec
        self._recent: dict[tuple[str, str], float] = {}

    def clean_message(self, message: str) -> str:
        text = message or ""
        text = _COLOR_RE.sub("", text)
        text = _CTRL_RE.sub("", text)
        text = _URL_RE.sub("", text)
        text = _WS_RE.sub(" ", text).strip()
        # Leading ASCII '!' → treat as silent (no TTS).
        if text.startswith("!"):
            return ""
        if len(text) > self.max_chars:
            text = text[: self.max_chars].rstrip()
        return text

    def is_duplicate(self, player_name: str, message: str) -> bool:
        key = (player_name, message)
        now = time.monotonic()
        # prune expired
        expired = [k for k, ts in self._recent.items() if now - ts > self.dedupe_window_sec]
        for k in expired:
            del self._recent[k]
        prev = self._recent.get(key)
        if prev is not None and now - prev <= self.dedupe_window_sec:
            return True
        self._recent[key] = now
        return False

    @staticmethod
    def speak_name(name: str) -> str:
        """Make MC names friendlier for TTS (underscores are often unread/odd)."""
        spoken = (name or "").replace("_", " ")
        spoken = _WS_RE.sub(" ", spoken).strip()
        return spoken or "未知玩家"

    def format_chat(self, player_name: str, message: str) -> str | None:
        name = (player_name or "").strip() or "未知玩家"
        cleaned = self.clean_message(message)
        if not cleaned:
            return None
        if self.is_duplicate(name, cleaned):
            return None
        aliases = self._get_aliases()
        # Exact match first; also try case-insensitive key match for aliases.
        alias = aliases.get(name)
        if alias is None:
            lower_map = {str(k).lower(): v for k, v in aliases.items()}
            alias = lower_map.get(name.lower(), name)
        alias = str(alias).strip() or name
        return f"{self.speak_name(alias)}说：{cleaned}"

    def format_broadcast(self, text: str) -> str | None:
        cleaned = self.clean_message(text)
        if not cleaned:
            return None
        return f"管理员广播：{cleaned}"
