"""Tally Voice usage, per shop, from the logs the shop PCs send (logs/voice/<biz>/log.jsonl). Read-only.

    python scripts/voice_report.py [days=7] [logs/voice]

Per shop: commands a day, how fast (AI and the whole turn), how often the owner had to correct it, what it
is asked most, what it did not understand, and the misheard pairs (what was heard -> what was said next).
This is the list to teach from: a pair seen again and again is a pronunciation to learn or a rule to add.
"""
from __future__ import annotations

import collections
import datetime as dt
import json
import os
import statistics
import sys


def turns(path: str, since: str):
    with open(path, encoding="utf-8", errors="replace") as f:
        for raw in f:
            try:
                x = json.loads(raw)
                if x.get("src") != "talk":
                    continue
                t = json.loads(x["line"])
            except (ValueError, KeyError, TypeError):
                continue
            if str(t.get("at", "")) >= since:
                yield t


def report(path: str, since: str) -> dict:
    ts = list(turns(path, since))
    voice = [t for t in ts if t.get("via") == "voice"]
    ms = lambda k: [t["ms"][k] for t in voice if isinstance(t.get("ms"), dict) and t["ms"].get(k)]
    med = lambda xs: int(statistics.median(xs)) if xs else None
    fixes = [t for t in ts if t.get("fix_of")]
    unknown = [t["heard"] for t in ts if t.get("heard") and ("did not get that" in (t.get("say") or "")
                                                            or t.get("intent") == "UNKNOWN")]
    days = sorted({str(t.get("at", ""))[:10] for t in ts})
    return {
        "turns": len(ts), "voice": len(voice), "days_used": len(days),
        "ai_ms_median": med(ms("ai")), "turn_ms_median": med([sum(v for v in t["ms"].values() if isinstance(v, int))
                                                              for t in voice if isinstance(t.get("ms"), dict)]),
        "corrected_pct": round(100 * len(fixes) / len(ts), 1) if ts else 0,
        "asked_most": collections.Counter(t.get("intent") for t in ts if t.get("intent")).most_common(8),
        "not_understood": collections.Counter(unknown).most_common(10),
        "misheard": collections.Counter((t["fix_of"], t["heard"]) for t in fixes).most_common(10),
    }


def main() -> None:
    days = int(sys.argv[1]) if len(sys.argv) > 1 else 7
    root = sys.argv[2] if len(sys.argv) > 2 else os.path.join("logs", "voice")
    since = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    for biz in sorted(os.listdir(root)):
        path = os.path.join(root, biz, "log.jsonl")
        if os.path.exists(path):
            print(json.dumps({"shop": biz, **report(path, since)}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
