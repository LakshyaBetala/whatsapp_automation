"""Meta WhatsApp Embedded Signup v4: turn a finished signup into a connected shop.

The browser half (routers/wa_connect.py) runs Meta's popup and posts back the
exchange code, waba_id and phone_number_id. This module is the server half, in
the order Meta's Embedded Signup docs give:
  1. exchange the code for a business token - the code dies 30 seconds after
     the popup issues it, so this runs first and fast,
  2. subscribe ASVA's app to the shop's WhatsApp account (webhooks),
  3. give ASVA's own system user MANAGE on that account, so every later call
     uses ASVA's one token and the shop's token is never stored (the database
     has no row-level security),
  4. register the number for Cloud API - skipped for a WhatsApp Business app
     number (coexistence), which Meta says is already registered,
  5. submit ASVA's two utility templates (cloud_api.TEMPLATES) for review.
Then it records the ids on the shop.

Bundled messaging (Multi-Partner Solution) needs nothing here: the shop signs up
through the solution's configuration and the partner's credit line follows.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import re
import secrets
import time
import uuid as _uuid
from typing import Optional

import httpx

from app.config import settings
from app.services import cloud_api

log = logging.getLogger(__name__)

GRAPH = "https://graph.facebook.com"
COEXISTENCE = "FINISH_WHATSAPP_BUSINESS_APP_ONBOARDING"   # number stays in the Business app
NEW_NUMBER = "FINISH"                                      # a number used only on Cloud API
_ID = re.compile(r"^\d{5,25}$")                            # Meta ids are long digit strings
LINK_HOURS = 72


class SignupError(Exception):
    """A step failed. The message is safe to show the owner (never carries a token)."""


def configured() -> bool:
    return bool(settings.meta_app_id and settings.meta_app_secret and settings.meta_config_id)


# ── the signed link an owner opens ─────────────────────────────────────────
def _key() -> bytes:
    return hashlib.sha256(("asva-wa-connect-v1:" + (settings.supabase_service_key or ""))
                          .encode("utf-8")).digest()


def _b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def connect_token(business_id: str, hours: int = LINK_HOURS, now: Optional[float] = None) -> str:
    """Signed, expiring token naming the shop. Same scheme as the pay link."""
    expires = int((now or time.time()) + hours * 3600)
    body = _uuid.UUID(str(business_id)).bytes + expires.to_bytes(4, "big")
    return _b64u(body + hmac.new(_key(), body, hashlib.sha256).digest()[:8])


def parse_connect_token(token: str, now: Optional[float] = None) -> Optional[str]:
    """The business id, or None if tampered with or expired."""
    try:
        t = (token or "").strip()
        blob = base64.urlsafe_b64decode(t + "=" * (-len(t) % 4))
        if len(blob) != 28:
            return None
        body, sig = blob[:20], blob[20:]
        if not hmac.compare_digest(sig, hmac.new(_key(), body, hashlib.sha256).digest()[:8]):
            return None
        if int.from_bytes(body[16:], "big") < (now or time.time()):
            return None
        return str(_uuid.UUID(bytes=body[:16]))
    except Exception:
        return None


def connect_url(business_id: str) -> str:
    base = (settings.public_base_url or "").rstrip("/")
    return f"{base}/connect/whatsapp/{connect_token(business_id)}"


# ── the server half of the signup ──────────────────────────────────────────
def _graph_error(resp) -> str:
    try:
        err = resp.json().get("error") or {}
        return str(err.get("message") or f"HTTP {resp.status_code}")[:200]
    except Exception:
        return f"HTTP {resp.status_code}"


async def complete_signup(db, business_id: str, *, code: str, waba_id: str,
                          phone_number_id: str, event: str, http=None) -> dict:
    """Run steps 1-4 and record the shop's WhatsApp account. Raises SignupError."""
    if event not in (COEXISTENCE, NEW_NUMBER):
        raise SignupError("Signup finished without a phone number. Please connect your number.")
    if not (_ID.match(str(waba_id or "")) and _ID.match(str(phone_number_id or ""))):
        raise SignupError("Meta did not return a valid WhatsApp account. Please try again.")
    if not code or len(code) > 2048:
        raise SignupError("Meta did not return a sign-in code. Please press Finish in the popup.")

    ver = settings.meta_graph_version
    own = http is None
    http = http or httpx.AsyncClient(timeout=20)
    try:
        # 1. code -> business token (used for this signup only, never stored)
        r = await http.get(f"{GRAPH}/{ver}/oauth/access_token", params={
            "client_id": settings.meta_app_id, "client_secret": settings.meta_app_secret,
            "code": code})
        token = (r.json() or {}).get("access_token") if r.status_code == 200 else None
        if not token:
            raise SignupError("Meta refused the sign-in code (it lasts 30 seconds). Please try again. "
                              + _graph_error(r))
        auth = {"Authorization": f"Bearer {token}"}

        # 2. webhooks on the shop's account
        r = await http.post(f"{GRAPH}/{ver}/{waba_id}/subscribed_apps", headers=auth)
        if r.status_code != 200:
            raise SignupError("Could not connect ASVA to your WhatsApp account. " + _graph_error(r))

        # 3. ASVA's system user manages the account from here on
        if settings.meta_system_user_id:
            r = await http.post(f"{GRAPH}/{ver}/{waba_id}/assigned_users", headers=auth, params={
                "user": settings.meta_system_user_id, "tasks": '["MANAGE"]'})
            if r.status_code != 200:
                raise SignupError("Could not give ASVA access to your WhatsApp account. "
                                  + _graph_error(r))

        # 4. register a Cloud-API-only number; a Business app number already is
        coexistence = event == COEXISTENCE
        pin = None
        if not coexistence:
            pin = f"{secrets.randbelow(10**6):06d}"
            r = await http.post(f"{GRAPH}/{ver}/{phone_number_id}/register", headers=auth,
                                json={"messaging_product": "whatsapp", "pin": pin})
            if r.status_code != 200:
                raise SignupError("Could not switch your number on for WhatsApp's official system. "
                                  + _graph_error(r))

        # 5. ASVA's reminder and bill templates, for Meta to review (never fails the signup)
        templates = await cloud_api.provision_templates(http, waba_id, token)
    finally:
        if own:
            await http.aclose()

    row = {"business_id": business_id, "waba_id": str(waba_id),
           "phone_number_id": str(phone_number_id), "coexistence": coexistence,
           "two_step_pin": pin, "status": "connected"}
    db.table("wa_cloud_accounts").upsert(row, on_conflict="business_id").execute()
    log.info("Meta signup done for %s (waba %s, coexistence=%s)", business_id, waba_id, coexistence)
    return {"ok": True, "coexistence": coexistence, "registered": not coexistence,
            "templates": templates}


def signature_ok(raw_body: bytes, header: Optional[str]) -> bool:
    """X-Hub-Signature-256 on a Meta webhook: 'sha256=' + HMAC(app secret, raw body)."""
    secret = (settings.meta_app_secret or "").encode()
    if not secret or not header or not header.startswith("sha256="):
        return False
    want = hmac.new(secret, raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(header[7:], want)
