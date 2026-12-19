"""The Tally Voice beta download: its own page and files, apart from ASVA's."""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import downloads


def _client(tmp_path, monkeypatch, files=()):
    monkeypatch.setattr(downloads, "_path", lambda real: str(tmp_path / real))
    for f in files:
        (tmp_path / f).write_bytes(b"x" * 10)
    app = FastAPI()
    app.include_router(downloads.router)
    return TestClient(app)


def test_voice_page_is_its_own_page_not_a_file(tmp_path, monkeypatch):
    c = _client(tmp_path, monkeypatch, ["TallyVoice-beta.zip"])
    r = c.get("/download/voice")
    assert r.status_code == 200 and "TallyVoice-beta-install.ps1 | iex" in r.text and "Tally Voice" in r.text


def test_beta_files_are_public_and_apart_from_the_main_ones(tmp_path, monkeypatch):
    c = _client(tmp_path, monkeypatch, ["TallyVoice-beta.zip", "TallyVoice-beta-install.ps1"])
    assert c.get("/download/TallyVoice-beta.zip").status_code == 200
    assert c.get("/download/TallyVoice-beta-install.ps1").status_code == 200
    assert c.get("/download/TallyVoice.zip").status_code == 404          # the main zip is a different file
    assert c.get("/download/../.env").status_code == 404