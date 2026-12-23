"""The desktop app's Tally reader: one copy only, and cheap. On 23 Dec 2026 a PC had 54 copies of asva-agent.exe:
the watchdog took a closed Tally for a hang and killed only the outer half of the one-file exe, every 10 minutes."""
import asyncio
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.abspath(__file__))
MAIN = open(os.path.join(ROOT, "desktop", "main.js"), encoding="utf-8").read()
AGENT = open(os.path.join(ROOT, "tally_agent", "agent.py"), encoding="utf-8").read()


def test_agents_are_only_ever_killed_with_their_whole_tree():
    body = re.sub(r"function killTree\(proc\) \{.*?\n\}", "", re.sub(r"//.*", "", MAIN), flags=re.S)
    assert not re.search(r"\b(p|w|proc)\.kill\(\)", body)


def test_any_output_from_the_watcher_counts_as_alive():
    assert "if (name === 'watcher') watcherSyncSeenAt = Date.now();   // it is talking" in MAIN
    assert "ASVA_(PROGRESS|ALIVE)" in MAIN


def test_every_client_shares_the_one_certificate_context():
    assert AGENT.count("httpx.AsyncClient(") == AGENT.count("httpx.AsyncClient(verify=_SSL, ") > 0


@pytest.mark.parametrize("companies", [1, 2])
def test_watch_loop_says_it_is_alive_while_tally_is_closed(monkeypatch, capsys, tmp_path, companies):
    sys.path.insert(0, os.path.join(ROOT, "tally_agent"))
    monkeypatch.chdir(tmp_path)                    # agent.log goes here
    import agent

    async def closed(*a, **k):
        raise ConnectionError("Tally is closed")

    class Stop(Exception):
        pass

    async def stop(_):
        raise Stop

    monkeypatch.setattr(agent, "post_to_tally", closed)
    monkeypatch.setattr(agent, "check_pending_refresh", closed)
    monkeypatch.setattr(agent.asyncio, "sleep", stop)
    cfgs = [{"company_name": f"Shop {i}", "tally_host": "localhost", "tally_port": 1, "bill_pdf_dir": str(tmp_path),
             "backend_url": "http://127.0.0.1:1", "business_id": "b", "agent_token": "t"} for i in range(companies)]
    with pytest.raises(Stop):
        asyncio.run(agent.run_watch_all(cfgs))
    assert "ASVA_ALIVE" in capsys.readouterr().out
