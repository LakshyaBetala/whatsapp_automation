"""/m/api/remind must reach admin_send_now for real: 30db87c dropped SendNowPayload and every voice/phone
'remind' answered 500 for two months, unseen because the route tests mocked the handler."""
import asyncio

from fastapi import HTTPException

from app.routers import admin, mobile
from app.services import bot


def test_remind_route_reaches_send_now(monkeypatch):
    biz = {"id": "b1", "business_name": "Shop"}
    monkeypatch.setattr(mobile, "_biz", lambda t: biz if t == "tok" else (_ for _ in ()).throw(HTTPException(401)))
    monkeypatch.setattr(admin, "_biz_by_token", lambda t: biz)
    sent = []

    async def remind(business, party):
        sent.append(party)
        return f"Reminder sent to {party}"
    monkeypatch.setattr(bot, "_handle_remind", remind)
    out = asyncio.run(mobile.api_remind(mobile._MRemind(token="tok", party="Ramesh")))
    assert out == {"sent": True, "detail": "Reminder sent to Ramesh"} and sent == ["Ramesh"]


def test_remind_route_reports_a_party_asva_does_not_know(monkeypatch):
    biz = {"id": "b1"}
    monkeypatch.setattr(mobile, "_biz", lambda t: biz)
    monkeypatch.setattr(admin, "_biz_by_token", lambda t: biz)

    async def remind(business, party):
        return f"\u274c {party} nahi mila"
    monkeypatch.setattr(bot, "_handle_remind", remind)
    assert asyncio.run(mobile.api_remind(mobile._MRemind(token="t", party="Nobody")))["sent"] is False