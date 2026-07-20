"""API key authentication dependency."""

from __future__ import annotations

import secrets

from fastapi import Header, HTTPException, status

from config_store import get_config

# Reject these placeholders so a copied example config cannot be abused on the public net.
_WEAK_API_KEYS = frozenset(
    {
        "change-me",
        "changeme",
        "secret",
        "password",
        "api-key",
        "apikey",
        "123456",
        "test",
    }
)


def api_key_is_weak(key: str) -> bool:
    value = (key or "").strip()
    if not value or len(value) < 12:
        return True
    return value.lower() in _WEAK_API_KEYS


async def require_api_key(x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> None:
    expected = (get_config().get("api_key") or "").strip()
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="api_key is not configured on server",
        )
    if api_key_is_weak(expected):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "api_key is insecure (empty, shorter than 12 chars, or still 'change-me'); "
                "set a strong api_key in config.json and restart"
            ),
        )
    provided = (x_api_key or "").strip()
    # compare_digest requires equal length; mismatch must not raise.
    if (
        not provided
        or len(provided) != len(expected)
        or not secrets.compare_digest(provided, expected)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid or missing X-API-Key",
        )
