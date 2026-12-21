"""Tally Voice on a shop PC: ASVA asks every model at once and asks again when none answers in time."""
import asyncio

from app.routers import mobile


def test_voice_asks_every_model_at_once_and_again_when_slow(monkeypatch):
    from app.services import llm
    calls = []

    async def gen(body, vertex_model, studio_model, timeout):
        calls.append(vertex_model)
        if calls.count(vertex_model) == 1:
            await asyncio.sleep(5)              # the first copies hang (seen live: 10 s)
        return {"m": vertex_model}
    monkeypatch.setattr(llm, "generate", gen)
    monkeypatch.setattr(mobile, "VOICE_HEDGE_S", 0.05)
    got = asyncio.run(asyncio.wait_for(mobile._voice_hedged({}, ["a", "b"]), 1))
    assert got["m"] in ("a", "b") and sorted(calls[:2]) == ["a", "b"] and len(calls) == 4


def test_voice_pass_is_off_until_its_google_identity_is_set(monkeypatch):
    monkeypatch.delenv("ASVA_VOICE_SA", raising=False)
    assert asyncio.run(mobile._voice_pass_mint()) is None


def test_voice_pass_is_minted_once_and_shared(monkeypatch):
    from app.services import llm
    monkeypatch.setenv("ASVA_VOICE_SA", "voice@p.iam.gserviceaccount.com")
    monkeypatch.setattr(mobile, "_voice_pass", {"token": "", "until": 0.0})
    calls = []

    async def own():
        return "server-token"

    class R:
        status_code = 200

        def json(self):
            return {"accessToken": "pass-1"}

    class C:
        def __init__(self, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass

        async def post(self, url, headers, json):
            calls.append((url, headers["Authorization"], json["lifetime"]))
            return R()
    monkeypatch.setattr(llm, "_metadata_token", own)
    import httpx
    monkeypatch.setattr(httpx, "AsyncClient", C)
    a = asyncio.run(mobile._voice_pass_mint())
    b = asyncio.run(mobile._voice_pass_mint())
    assert a["token"] == b["token"] == "pass-1" and len(calls) == 1
    assert "voice@p.iam" in calls[0][0] and calls[0][1] == "Bearer server-token"
