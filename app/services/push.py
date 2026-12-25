"""Notifications on the owner's and the salesman's phone (web push, no extra library).

We only ring the phone. The ring carries no text; the phone's own worker then asks us what to show (next_note), so no
name or amount ever passes through Google, Apple or Mozilla. A phone that switched notifications off answers 404 or 410
and is forgotten.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import hmac
import json
import logging
import time
from functools import lru_cache
from urllib.parse import urlparse

import httpx

from app.services import upi

log = logging.getLogger(__name__)

# The address comes from the browser: ring only the real push services, never any address a caller sends.
HOSTS = ("fcm.googleapis.com", "updates.push.services.mozilla.com")
SUFFIXES = (".push.apple.com", ".notify.windows.com")
TTL_S = 4 * 3600            # a phone that was off gets it later the same half-day, not tomorrow


@lru_cache(maxsize=1)
def _key():
    """Our signing key, made from the server's own secret so there is nothing new to set up or lose."""
    from cryptography.hazmat.primitives.asymmetric import ec
    order = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
    n = int.from_bytes(hmac.new(upi._pay_key(), b"asva-push-v1", hashlib.sha512).digest(), "big")
    return ec.derive_private_key(n % (order - 1) + 1, ec.SECP256R1())


def public_key() -> str:
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    return upi._b64u(_key().public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint))


def _auth(endpoint: str) -> str:
    """The VAPID header (RFC 8292): who is ringing, signed, for this push service only."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    u = urlparse(endpoint)
    enc = lambda d: upi._b64u(json.dumps(d, separators=(",", ":")).encode())
    body = enc({"typ": "JWT", "alg": "ES256"}) + "." + enc(
        {"aud": f"{u.scheme}://{u.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": "https://app.tryasva.com"})
    r, s = decode_dss_signature(_key().sign(body.encode(), ec.ECDSA(hashes.SHA256())))
    return f"vapid t={body}.{upi._b64u(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}, k={public_key()}"


def ok_endpoint(endpoint: str) -> bool:
    try:
        u = urlparse(endpoint or "")
        host = (u.hostname or "").lower()
        return (u.scheme == "https" and u.port in (None, 443) and not u.username and len(endpoint) < 1000
                and (host in HOSTS or host.endswith(SUFFIXES)))
    except ValueError:
        return False


def add(db, business_id: str, endpoint: str, salesman_id: str | None = None) -> bool:
    """This phone allowed notifications (again, or for another shop or salesman: the last one signed in wins)."""
    if not ok_endpoint(endpoint):
        return False
    db.table("push_subs").upsert({"endpoint": endpoint, "business_id": business_id, "salesman_id": salesman_id},
                                 on_conflict="endpoint").execute()
    return True


def remove(db, endpoint: str) -> None:
    db.table("push_subs").delete().eq("endpoint", endpoint).execute()


def next_note(db, endpoint: str) -> dict:
    """What this phone should show now. Only the phone knows its own address, so the address is the key."""
    try:
        r = (db.table("push_subs").select("title, body, url").eq("endpoint", endpoint).limit(1).execute()).data or []
    except Exception:
        r = []
    if r and r[0].get("title"):
        return r[0]
    return {"title": "ASVA", "body": "Open ASVA to see today.", "url": "/m"}


async def ring(db, sub: dict, kind: str, day: _dt.date, title: str, body: str, url: str) -> bool:
    """Show this on one phone, once per kind per day. True when the push service took it."""
    sent = dict(sub.get("sent_on") or {})
    if sent.get(kind) == day.isoformat() or not ok_endpoint(sub["endpoint"]):
        return False
    try:
        # Written first: a crash after the ring must not ring again every hour.
        db.table("push_subs").update({"title": title, "body": body, "url": url, "sent_on": {**sent, kind: day.isoformat()}}) \
            .eq("endpoint", sub["endpoint"]).execute()
        async with httpx.AsyncClient(timeout=15, follow_redirects=False) as c:
            r = await c.post(sub["endpoint"], headers={"Authorization": _auth(sub["endpoint"]), "TTL": str(TTL_S),
                                                       "Urgency": "high", "Content-Length": "0"})
        if r.status_code in (404, 410):
            remove(db, sub["endpoint"])
        elif r.status_code >= 300:
            log.warning("push service said %s", r.status_code)
            if r.status_code == 429 or r.status_code >= 500:      # its trouble, not ours: the next hour tries again
                db.table("push_subs").update({"sent_on": sent}).eq("endpoint", sub["endpoint"]).execute()
        return r.status_code < 300
    except Exception:
        log.warning("push failed", exc_info=True)
        return False


WORKER_JS = """
self.addEventListener('push', function(e){
  e.waitUntil(self.registration.pushManager.getSubscription().then(function(s){
    return fetch('/m/api/push/next', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({endpoint: s ? s.endpoint : ''})});
  }).then(function(r){ return r.json(); }).then(function(n){ if (!n.title) throw 0; return n; }).catch(function(){ return {title: 'ASVA', body: 'Open ASVA to see today.', url: ''}; })
  .then(function(n){ return self.registration.showNotification(n.title, {body: n.body, icon: '/logo.png', badge: '/logo.png', tag: 'asva-day', data: n.url || self.registration.scope}); }));
});
self.addEventListener('notificationclick', function(e){
  e.notification.close();
  var to = new URL(e.notification.data, self.location.origin).href;
  e.waitUntil(clients.matchAll({type: 'window', includeUncontrolled: true}).then(function(l){
    var w = l.find(function(c){ return new URL(c.url).pathname.split('/')[1] === new URL(to).pathname.split('/')[1]; });
    return w ? w.focus() : clients.openWindow(to); }));
});
"""

# One function for both apps: ask, subscribe, tell the server. -> '' when it worked, else what to tell the person.
CLIENT_JS = """
async function asvaAlerts(sw, save){
  if (!('serviceWorker' in navigator) || !('PushManager' in window) || !('Notification' in window)) return 'This phone cannot show alerts from here. Install the ASVA app first.';
  if (await Notification.requestPermission() !== 'granted') return 'Alerts are blocked. Allow notifications for ASVA in your phone settings.';
  var reg = await navigator.serviceWorker.register(sw), key = (await (await fetch('/m/api/push/key')).json()).key;
  for (var i = 0; i < 50 && !reg.active; i++) await new Promise(function(ok){ setTimeout(ok, 100); });
  var raw = Uint8Array.from(atob(key.replace(/-/g, '+').replace(/_/g, '/')), function(c){ return c.charCodeAt(0); });
  var sub = await reg.pushManager.getSubscription();
  if (sub && sub.options.applicationServerKey && btoa(String.fromCharCode.apply(null, new Uint8Array(sub.options.applicationServerKey))) !== btoa(String.fromCharCode.apply(null, raw))) { await sub.unsubscribe(); sub = null; }
  sub = sub || await reg.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: raw});
  await save(sub.endpoint);
  return '';
}
"""
