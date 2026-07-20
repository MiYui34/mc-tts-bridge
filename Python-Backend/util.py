"""Runtime helpers: ffmpeg probe, bounded enqueue."""

from __future__ import annotations

import asyncio
import shutil
from typing import Any


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


async def enqueue(
    queue: asyncio.Queue[dict[str, Any]],
    item: dict[str, Any],
) -> bool:
    """Put item if queue has room; return False when full (never block)."""
    try:
        queue.put_nowait(item)
        return True
    except asyncio.QueueFull:
        return False
