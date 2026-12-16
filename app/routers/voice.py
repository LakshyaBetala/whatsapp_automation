"""Tally Voice on the phone: what happened at the counter, on the Today screen.

Tally Voice (the shop PC's voice agent: hold Ctrl+Space, speak, it works in
Tally's own screen) uses ASVA only as a connector. It sends each turn here;
the phone shows the day's turns as one card. ASVA never acts on these rows.

  POST /m/api/voice/events  {token, events: [{at, heard, say, kind, via}]}  (from the PC)
  GET  /m/api/voice?token=  -> today's turns, newest first, and counts       (the phone)

Auth is the shop's own agent token, exactly like the rest of /m/api. A missing
voice_events table (migration 071 not applied yet) means "not connected": the
POST answers 503 and the GET answers {enabled: false}, so the card hides.
"""
from __future__ import annotations

import datetime as _dt
import logging

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.db import require_db
from app.routers.mobile import _biz

log = logging.getLogger(__name__)
router = APIRouter(prefix="/m/api/voice")
IST = _dt.timezone(_dt.timedelta(hours=5, minutes=30))
MAX_TEXT = 300


class _Event(BaseModel):
    at: str | None = None
    heard: str = ""
    say: str = ""
    kind: str = ""
    via: str = "voice"


class _Events(BaseModel):
    token: str
    events: list[_Event] = Field(default_factory=list, max_length=50)


def _what(e: dict) -> str:
    """One word for the card: what this turn did."""
    s = (e.get("said") or "")
    if s.startswith("Saved in Tally"):
        return "bill"
    if s.startswith("ASVA sent"):
        return "reminder"
    if e.get("kind") == "error":
        return "problem"
    return "ask" if e.get("kind") in ("ask", "confirm", "choose") else "info"


@router.post("/events")
def voice_events(p: _Events):
    biz = _biz(p.token)
    db = require_db()
    rows = []
    for e in p.events:
        if not (e.heard or e.say):
            continue
        row = {"business_id": biz["id"], "heard": e.heard[:MAX_TEXT], "said": e.say[:MAX_TEXT],
               "kind": e.kind[:20], "via": (e.via or "voice")[:10]}
        if e.at:
            row["at"] = e.at
        rows.append(row)
    if not rows:
        return {"stored": 0}
    try:
        db.table("voice_events").insert(rows).execute()
    except Exception as ex:                       # table not applied yet: the PC keeps going
        log.warning("voice_events insert failed: %s", ex)
        raise HTTPException(status_code=503, detail="voice not set up on this server yet")
    return {"stored": len(rows)}


@router.get("")
def voice_today(token: str = Query("")):
    biz = _biz(token)
    db = require_db()
    start = _dt.datetime.now(IST).replace(hour=0, minute=0, second=0, microsecond=0)
    try:
        rows = (db.table("voice_events").select("at, heard, said, kind, via")
                .eq("business_id", biz["id"]).gte("at", start.isoformat())
                .order("at", desc=True).limit(200).execute()).data or []
    except Exception:
        return {"enabled": False, "turns": [], "counts": {}}
    counts = {"turns": len(rows), "bills": 0, "reminders": 0, "problems": 0}
    out = []
    for r in rows:
        w = _what(r)
        counts["bills"] += w == "bill"
        counts["reminders"] += w == "reminder"
        counts["problems"] += w == "problem"
        out.append({"at": r.get("at"), "heard": r.get("heard"), "said": (r.get("said") or "").split("\n")[0],
                    "what": w, "via": r.get("via")})
    return {"enabled": True, "turns": out[:30], "counts": counts}
