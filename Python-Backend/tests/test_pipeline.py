"""Unit tests for text pipeline and util helpers (no network)."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from text_pipeline import TextPipeline  # noqa: E402
from tts_client import build_ssml  # noqa: E402
from util import enqueue  # noqa: E402


def test_speak_name_strips_underscores():
    assert TextPipeline.speak_name("MiYui__") == "MiYui"
    assert TextPipeline.speak_name("A_B__C") == "A B C"


def test_format_chat_alias_and_clean():
    p = TextPipeline(get_aliases=lambda: {"Steve": "工程师"}, max_chars=100, dedupe_window_sec=5)
    assert p.format_chat("Steve", "§a你好 http://x.com 世界") == "工程师说：你好 世界"


def test_dedupe():
    p = TextPipeline(get_aliases=lambda: {}, max_chars=100, dedupe_window_sec=5)
    assert p.format_chat("Alex", "hi") == "Alex说：hi"
    assert p.format_chat("Alex", "hi") is None


def test_broadcast():
    p = TextPipeline(get_aliases=lambda: {}, max_chars=100, dedupe_window_sec=5)
    assert p.format_broadcast("注意") == "管理员广播：注意"


def test_ssml_style():
    s = build_ssml("测试", {"voice": "zh-CN-XiaoxiaoNeural", "style": "calm", "rate": "+10%"})
    assert "XiaoxiaoNeural" in s
    assert "calm" in s
    assert "prosody" in s


def test_ssml_attr_injection_escaped():
    s = build_ssml("hi", {"voice": 'evil" /><foo x="', "style": "a'b"})
    assert "<foo" not in s
    assert "&quot;" in s or "&apos;" in s


def test_audio_url_allowlist():
    from tts_client import _is_allowed_audio_url

    assert _is_allowed_audio_url("https://ttspro.cn/a.mp3")
    assert _is_allowed_audio_url("https://cdn.ttspro.cn/a.mp3")
    assert not _is_allowed_audio_url("http://127.0.0.1/secret")
    assert not _is_allowed_audio_url("https://evil.example/x.mp3")


def test_weak_api_key():
    from auth import api_key_is_weak

    assert api_key_is_weak("change-me")
    assert api_key_is_weak("short")
    assert not api_key_is_weak("this-is-a-strong-key-ok")


def test_enqueue_full():
    async def _run():
        q: asyncio.Queue = asyncio.Queue(maxsize=1)
        assert await enqueue(q, {"a": 1}) is True
        assert await enqueue(q, {"a": 2}) is False

    asyncio.run(_run())


if __name__ == "__main__":
    test_speak_name_strips_underscores()
    test_format_chat_alias_and_clean()
    test_dedupe()
    test_broadcast()
    test_ssml_style()
    test_ssml_attr_injection_escaped()
    test_audio_url_allowlist()
    test_weak_api_key()
    test_enqueue_full()
    print("all tests passed")
