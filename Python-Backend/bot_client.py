"""OOPZ voice bot client: login, join channel, serial play, background reconnect."""

from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger(__name__)

LogFn = Callable[[str, str], None]


class BotClient:
    """Wraps oopz-sdk OopzBot + Voice for serial TTS playback."""

    def __init__(
        self,
        oopz_config: dict[str, Any],
        *,
        append_log: LogFn | None = None,
    ) -> None:
        self._cfg = oopz_config or {}
        self._append_log = append_log or (lambda _level, _msg: None)
        self._bot: Any = None
        self._bot_task: asyncio.Task | None = None
        self._watchdog_task: asyncio.Task | None = None
        self._ready = asyncio.Event()
        self._connected = False
        self._in_voice = False
        self._auth_ok = False
        self._started = False
        self._stopping = False
        self._force_password = False
        self._lock = asyncio.Lock()
        self._watchdog_interval = float(
            os.environ.get("OOPZ_WATCHDOG_SEC", "20") or 20
        )

    @property
    def connected(self) -> bool:
        return self._connected

    @property
    def in_voice(self) -> bool:
        return self._in_voice

    @property
    def auth_ok(self) -> bool:
        return self._auth_ok

    def _log(self, level: str, msg: str) -> None:
        self._append_log(level, msg)
        getattr(logger, level.lower(), logger.info)(msg)

    def _credentials_complete(self) -> bool:
        if self._force_password:
            return False
        creds = self._cfg.get("credentials") or {}
        return all(
            bool(str(creds.get(k) or "").strip())
            for k in ("device_id", "person_uid", "jwt_token", "private_key")
        )

    def _has_password(self) -> bool:
        return bool(
            str(self._cfg.get("login_phone") or "").strip()
            and str(self._cfg.get("login_password") or "").strip()
        )

    def _channel_ids(self) -> tuple[str, str]:
        area = str(self._cfg.get("server_id") or "").strip()
        channel = str(self._cfg.get("voice_channel_id") or "").strip()
        return area, channel

    async def _build_config(self):
        from oopz_sdk import OopzConfig

        config = OopzConfig()
        headful = os.environ.get("OOPZ_LOGIN_HEADFUL", "").strip().lower() in (
            "1",
            "true",
            "yes",
            "on",
        )

        if self._credentials_complete():
            creds = self._cfg["credentials"]
            self._log("info", "OOPZ: logging in with credentials quadruple")
            await config.login_async(
                method="credentials",
                device_id=str(creds.get("device_id") or "").strip(),
                person_uid=str(creds.get("person_uid") or "").strip(),
                jwt_token=str(creds.get("jwt_token") or "").strip(),
                private_key=str(creds.get("private_key") or "").strip(),
            )
            return config

        if self._has_password():
            self._log("info", "OOPZ: logging in with phone/password")
            await config.login_async(
                method="password",
                phone=str(self._cfg.get("login_phone") or "").strip(),
                password=str(self._cfg.get("login_password") or "").strip(),
                headless=not headful,
            )
            return config

        raise RuntimeError(
            "OOPZ credentials missing: configure credentials.* or login_phone/login_password"
        )

    async def start(self) -> None:
        # Healthy already — nothing to do.
        if (
            self._started
            and self._in_voice
            and self._bot is not None
            and self._bot_task is not None
            and not self._bot_task.done()
        ):
            return

        # Drop any stale bot / task before creating a new one (avoids Playwright leak).
        if self._bot is not None or self._bot_task is not None:
            await self._teardown_unlocked()

        area, channel = self._channel_ids()
        if not area or not channel:
            self._log("warning", "OOPZ server_id / voice_channel_id empty; bot not started")
            return

        try:
            from oopz_sdk import OopzBot
        except ImportError as exc:
            raise RuntimeError(
                "oopz-sdk not installed. Run: pip install oopz-sdk && python -m playwright install chromium"
            ) from exc

        self._stopping = False
        config = await self._build_config()
        self._auth_ok = True
        bot = OopzBot(config)
        self._bot = bot
        self._ready.clear()
        self._connected = False

        @bot.on_ready
        async def _on_ready(_ctx):  # noqa: ANN001
            self._connected = True
            self._ready.set()
            self._log("info", "OOPZ: WebSocket ready")

        self._bot_task = asyncio.create_task(bot.start(), name="oopz_bot_start")
        self._bot_task.add_done_callback(self._on_bot_task_done)

        try:
            await asyncio.wait_for(self._ready.wait(), timeout=45)
        except asyncio.TimeoutError as exc:
            # Do NOT call stop() here — callers (e.g. play_file) may already hold _lock.
            await self._teardown_unlocked()
            raise RuntimeError("OOPZ WebSocket not ready within 45s") from exc

        # Bot task may die right after on_ready; fail fast with the real exception.
        if self._bot_task is not None and self._bot_task.done():
            try:
                task_exc = (
                    None
                    if self._bot_task.cancelled()
                    else self._bot_task.exception()
                )
            except asyncio.InvalidStateError:
                task_exc = None
            await self._teardown_unlocked()
            raise RuntimeError(
                f"OOPZ bot disconnected before joining voice: {task_exc!r}"
            ) from task_exc

        try:
            await bot.voice.start()
            await bot.voice.join(area=str(area), channel=str(channel))
        except Exception as exc:
            self._log("error", f"OOPZ voice join failed: {exc!r}")
            await self._teardown_unlocked()
            raise

        self._in_voice = True
        self._started = True
        self._force_password = False
        self._log("info", f"OOPZ: joined voice channel area={area} channel={channel}")
        self._ensure_watchdog()

    def _on_bot_task_done(self, task: asyncio.Task) -> None:
        if self._stopping:
            return
        try:
            if task.cancelled():
                return
            exc = task.exception()
        except asyncio.InvalidStateError:
            exc = None
        self._connected = False
        self._in_voice = False
        self._started = False
        if exc:
            self._log("warning", f"OOPZ bot task ended with error: {exc}")
        else:
            self._log("warning", "OOPZ bot task ended unexpectedly")

    def _ensure_watchdog(self) -> None:
        if self._watchdog_task is not None and not self._watchdog_task.done():
            return
        self._watchdog_task = asyncio.create_task(
            self._watchdog_loop(), name="oopz_watchdog"
        )

    async def _watchdog_loop(self) -> None:
        """Background reconnect when WS/voice drops."""
        while not self._stopping:
            await asyncio.sleep(self._watchdog_interval)
            if self._stopping:
                break
            area, channel = self._channel_ids()
            if not area or not channel:
                continue
            healthy = (
                self._started
                and self._connected
                and self._in_voice
                and self._bot is not None
                and self._bot_task is not None
                and not self._bot_task.done()
            )
            if healthy:
                continue
            self._log("warning", "OOPZ watchdog: connection unhealthy, reconnecting")
            try:
                async with self._lock:
                    await self._reconnect_unlocked(force_password=False)
            except Exception as exc:
                self._log("error", f"OOPZ watchdog reconnect failed: {exc}")
                if self._has_password():
                    try:
                        async with self._lock:
                            await self._reconnect_unlocked(force_password=True)
                    except Exception as exc2:
                        self._log("error", f"OOPZ password re-login failed: {exc2}")

    async def _reconnect_unlocked(self, *, force_password: bool) -> None:
        self._force_password = force_password
        await self._teardown_unlocked()
        await self.start()

    async def _relogin_once(self) -> None:
        """Force password login once after auth/play failure."""
        if not self._has_password():
            self._log(
                "error",
                "OOPZ auth failed and no password configured; re-run oopz-login",
            )
            raise RuntimeError("OOPZ auth expired; re-run oopz-login")

        self._log("warning", "OOPZ: attempting password re-login")
        await self._reconnect_unlocked(force_password=True)

    async def ensure_ready(self) -> None:
        if (
            self._started
            and self._in_voice
            and self._bot is not None
            and self._bot_task is not None
            and not self._bot_task.done()
        ):
            return
        try:
            await self.start()
        except Exception as first:
            self._log("error", f"OOPZ start failed: {first}")
            if self._has_password():
                await self._relogin_once()
            else:
                raise

    async def play_file(self, path: str | Path) -> None:
        """Play a local audio file and wait until playback finishes."""
        async with self._lock:
            await self.ensure_ready()
            bot = self._bot
            if bot is None:
                raise RuntimeError("OOPZ bot not started")

            file_path = str(path)
            try:
                result = await bot.voice.play_file(file_path)
            except Exception as exc:
                self._log("warning", f"OOPZ play_file error: {exc}; trying re-login")
                if self._has_password():
                    await self._relogin_once()
                    bot = self._bot
                    if bot is None:
                        raise RuntimeError("OOPZ bot not started after re-login") from exc
                    result = await bot.voice.play_file(file_path)
                else:
                    raise

            if isinstance(result, dict) and result.get("ok") is False:
                raise RuntimeError(f"OOPZ play failed: {result}")

            duration = 0.0
            if isinstance(result, dict):
                try:
                    duration = float(result.get("duration") or 0)
                except (TypeError, ValueError):
                    duration = 0.0

            await self._wait_playback_done(duration)

    async def _wait_playback_done(self, duration: float) -> None:
        """play_file returns when playback starts; poll until finished."""
        bot = self._bot
        if bot is None:
            return

        limits = {}
        try:
            from config_store import get_config

            limits = get_config().get("limits") or {}
        except Exception:
            limits = {}

        poll = float(limits.get("playback_poll_sec") or 0.12)
        poll = min(max(poll, 0.05), 0.5)
        tail = float(limits.get("playback_tail_sec") or 1.2)
        tail = min(max(tail, 0.3), 8.0)
        gap = float(limits.get("inter_message_gap_sec") or 0.08)
        gap = min(max(gap, 0.0), 2.0)

        await asyncio.sleep(0.05)
        loop = asyncio.get_running_loop()
        # Tight deadline: audio length + small tail (was duration+5 / min 8 — caused long gaps).
        deadline = loop.time() + max(duration + tail, max(duration, 1.0) + 0.5)
        saw_playing = False

        while loop.time() < deadline:
            try:
                state = await bot.voice.get_state()
            except Exception:
                state = "unknown"
            state = str(state or "").lower()

            if state == "playing":
                saw_playing = True
            elif state in ("joined", "idle", "finished") and saw_playing:
                if gap > 0:
                    await asyncio.sleep(gap)
                return
            elif state in ("joined", "idle", "finished") and not saw_playing:
                if duration <= 1.5:
                    if gap > 0:
                        await asyncio.sleep(gap)
                    return
            await asyncio.sleep(poll)

        self._log("warning", "OOPZ: playback wait timed out; stopping voice before next item")
        try:
            await bot.voice.stop()
        except Exception:
            logger.debug("voice.stop after timeout failed", exc_info=True)
        if gap > 0:
            await asyncio.sleep(gap)

    async def _teardown_unlocked(self) -> None:
        bot = self._bot
        self._bot = None
        self._started = False
        self._connected = False
        self._in_voice = False
        self._auth_ok = False
        self._ready.clear()

        if bot is not None:
            try:
                await bot.voice.stop()
            except Exception:
                logger.debug("voice.stop failed", exc_info=True)
            try:
                await bot.voice.leave()
            except Exception:
                logger.debug("voice.leave failed", exc_info=True)
            try:
                await bot.stop()
            except Exception:
                logger.debug("bot.stop failed", exc_info=True)

        task = self._bot_task
        self._bot_task = None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass

    async def stop(self) -> None:
        self._stopping = True
        wd = self._watchdog_task
        self._watchdog_task = None
        if wd is not None and not wd.done():
            wd.cancel()
            try:
                await wd
            except (asyncio.CancelledError, Exception):
                pass

        async with self._lock:
            await self._teardown_unlocked()
        self._log("info", "OOPZ: bot stopped")
