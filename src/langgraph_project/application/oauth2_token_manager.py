from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any, Callable

import httpx
from pydantic import SecretStr

from langgraph_project.application.exceptions import AuthenticationConfigurationError


@dataclass(frozen=True, slots=True)
class _CachedToken:
    token: SecretStr
    expires_at: float


class OAuth2TokenManager:
    """Thread-safe in-memory OAuth2 Client Credentials token fetcher and cache."""

    def __init__(
        self,
        *,
        http_post: Callable[..., httpx.Response] = httpx.post,
        clock: Callable[[], float] = time.monotonic,
        refresh_margin_seconds: float = 60.0,
    ) -> None:
        self._http_post = http_post
        self._clock = clock
        self._refresh_margin_seconds = max(0.0, refresh_margin_seconds)
        self._lock = threading.Lock()
        self._cache: dict[tuple[uuid.UUID, str, str, str], _CachedToken] = {}

    def get_token(
        self,
        *,
        source_id: uuid.UUID,
        token_url: str,
        client_id: str,
        client_secret: SecretStr,
        scope: str | None = None,
        timeout: float = 10.0,
    ) -> SecretStr:
        clean_url = (token_url or "").strip()
        clean_client_id = (client_id or "").strip()
        clean_scope = (scope or "").strip()

        if not clean_url or not clean_url.startswith(("http://", "https://")):
            raise AuthenticationConfigurationError(
                "OAuth2 authentication requires a valid http(s) token_url."
            )
        if not clean_client_id:
            raise AuthenticationConfigurationError(
                "OAuth2 authentication requires client_id."
            )

        cache_key = (source_id, clean_url, clean_client_id, clean_scope)
        now = self._clock()

        with self._lock:
            cached = self._cache.get(cache_key)
            if cached is not None and cached.expires_at - self._refresh_margin_seconds > now:
                return cached.token

        form_data: dict[str, str] = {
            "grant_type": "client_credentials",
            "client_id": clean_client_id,
            "client_secret": client_secret.get_secret_value(),
        }
        if clean_scope:
            form_data["scope"] = clean_scope

        try:
            response = self._http_post(
                clean_url,
                data=form_data,
                headers={"Accept": "application/json"},
                timeout=max(1.0, min(timeout, 30.0)),
            )
        except Exception:
            raise AuthenticationConfigurationError(
                "Failed to connect to the OAuth2 token endpoint."
            ) from None

        if response.status_code < 200 or response.status_code >= 300:
            raise AuthenticationConfigurationError(
                f"OAuth2 token endpoint returned HTTP {response.status_code}."
            )

        try:
            payload: Any = response.json()
        except Exception:
            raise AuthenticationConfigurationError(
                "OAuth2 token endpoint returned a non-JSON response."
            ) from None

        if not isinstance(payload, dict) or not payload.get("access_token"):
            raise AuthenticationConfigurationError(
                "OAuth2 token response did not contain access_token."
            )

        access_token = str(payload["access_token"]).strip()
        if not access_token:
            raise AuthenticationConfigurationError(
                "OAuth2 token response contained an empty access_token."
            )

        raw_expires = payload.get("expires_in", 3600)
        try:
            expires_in = float(raw_expires)
        except (TypeError, ValueError):
            expires_in = 3600.0
        if expires_in <= 0:
            expires_in = 3600.0

        secret_token = SecretStr(access_token)
        expires_at = self._clock() + expires_in

        with self._lock:
            self._cache[cache_key] = _CachedToken(token=secret_token, expires_at=expires_at)

        return secret_token

    def invalidate(self, source_id: uuid.UUID) -> None:
        with self._lock:
            keys_to_remove = [k for k in self._cache if k[0] == source_id]
            for k in keys_to_remove:
                self._cache.pop(k, None)

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()


default_oauth2_token_manager = OAuth2TokenManager()
