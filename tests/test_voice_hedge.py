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
