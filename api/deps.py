from __future__ import annotations

from fastapi import Header, HTTPException

from core.security import Principal, resolve_principal


def get_principal(x_api_key: str | None = Header(default=None), authorization: str | None = Header(default=None)) -> Principal:
    key = x_api_key
    if not key and authorization and authorization.lower().startswith("bearer "):
        key = authorization[7:].strip()
    principal = resolve_principal(key)
    if principal is None:
        raise HTTPException(status_code=401, detail="A valid API key is required (X-API-Key header).")
    return principal
