# -*- coding: utf-8 -*-
"""Mini App autentifikatsiyasi.

Telegram WebApp `initData` imzosi serverda tekshiriladi (HMAC-SHA256, bot tokeni bilan).
Muvaffaqiyatli bo'lsa qisqa muddatli sessiya tokeni beriladi — u keyingi so'rovlarda
`Authorization: Bearer ...` sarlavhasida yuboriladi. Token ham HMAC bilan imzolangan,
shuning uchun uni qalbakilashtirib bo'lmaydi.
"""
import base64
import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl

import config


class AuthError(Exception):
    """Autentifikatsiya xatosi (HTTP 401 yoki 403)."""

    def __init__(self, message, status=401):
        super().__init__(message)
        self.message = message
        self.status = status


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _b64d(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def _webapp_secret(bot_token: str) -> bytes:
    return hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()


def _session_secret(bot_token: str) -> bytes:
    return hmac.new(b"WebAppData", (bot_token + "|miniapp-session").encode(), hashlib.sha256).digest()


def _bot_token() -> str:
    token = (config.BOT_TOKEN or "").strip()
    if not token:
        raise AuthError("Bot token sozlanmagan.", 503)
    return token


def validate_init_data(init_data: str, max_age=None) -> dict:
    """`initData` ni tekshiradi va ichidagi `user` ma'lumotini qaytaradi."""
    token = _bot_token()
    if not init_data or not isinstance(init_data, str):
        raise AuthError("initData yuborilmadi.")
    try:
        pairs = dict(parse_qsl(init_data, keep_blank_values=True, strict_parsing=False))
    except ValueError:
        raise AuthError("initData formati noto'g'ri.")
    received = pairs.pop("hash", "")
    if not received:
        raise AuthError("initData imzosi yo'q.")
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    expected = hmac.new(_webapp_secret(token), check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, received):
        raise AuthError("initData imzosi noto'g'ri.")

    # Imzo to'g'ri — endi ma'lumotning eskirganini tekshiramiz.
    limit = config.WEBAPP_AUTH_MAX_AGE if max_age is None else int(max_age)
    try:
        auth_date = int(pairs.get("auth_date", "0"))
    except ValueError:
        raise AuthError("auth_date noto'g'ri.")
    if limit > 0 and (not auth_date or abs(time.time() - auth_date) > limit):
        raise AuthError("Sessiya eskirgan. Ilovani qayta oching.", 403)

    try:
        user = json.loads(pairs.get("user") or "{}")
    except ValueError:
        raise AuthError("user ma'lumoti buzilgan.")
    uid = int(user.get("id") or 0)
    if not uid:
        raise AuthError("Foydalanuvchi aniqlanmadi.")
    return {
        "user_id": uid,
        "first_name": user.get("first_name") or "",
        "last_name": user.get("last_name") or "",
        "username": user.get("username") or "",
        "language_code": user.get("language_code") or "",
        "is_premium": bool(user.get("is_premium")),
        "auth_date": auth_date,
        "query_id": pairs.get("query_id", ""),
    }


def make_token(uid, name="", username="") -> str:
    """Imzolangan sessiya tokeni."""
    now = int(time.time())
    payload = {
        "uid": int(uid),
        "name": name or "",
        "uname": username or "",
        "iat": now,
        "exp": now + max(300, config.WEBAPP_SESSION_TTL),
    }
    body = _b64e(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode())
    sig = _b64e(hmac.new(_session_secret(_bot_token()), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def read_token(token: str) -> dict:
    token = (token or "").strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    if "." not in token:
        raise AuthError("Sessiya tokeni yo'q.")
    body, _, sig = token.partition(".")
    expected = _b64e(hmac.new(_session_secret(_bot_token()), body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(expected, sig):
        raise AuthError("Sessiya tokeni noto'g'ri.")
    try:
        data = json.loads(_b64d(body))
    except (ValueError, KeyError):
        raise AuthError("Sessiya tokeni buzilgan.")
    if int(data.get("exp") or 0) < time.time():
        raise AuthError("Sessiya muddati tugadi.", 403)
    if not int(data.get("uid") or 0):
        raise AuthError("Sessiya tokenida foydalanuvchi yo'q.")
    return data
