"""Non-owner -> ASVA join funnel (bot._prospect_reply + assistant.decide_prospect).

The ASVA bot number is ALSO the founder's own WhatsApp, so most messages from
non-owners are personal chats, not leads. Rule: stay silent unless the person
clearly asks about ASVA ("I want to try ASVA", "ASVA demo", "ASVA price"...).
Then pitch once (14 days free from the day they start, YES to start); a YES after the
pitch hands over to the team; everything else stays silent. A bare "yes" from
someone who was never pitched is just a chat and gets nothing. No em/en dashes.
"""
import sys
from unittest.mock import MagicMock

sys.modules.setdefault("weasyprint", MagicMock())

from app.services import bot


# ── Minimal in-memory stub for the leads / platform_config tables ─────────
class _Q:
    def __init__(self, store, table):
        self.store, self.table, self._eq = store, table, []

    def select(self, *a, **k):
        return self

    def eq(self, c, v):
        self._eq.append((c, v)); return self

    def order(self, *a, **k):
        return self

    def limit(self, *a, **k):
        return self

    def upsert(self, row, **k):
        key = row.get("from_number") or row.get("key")
        self.store.setdefault(self.table, {}).setdefault(key, {}).update(row)
        return self

    def update(self, patch):
        for r in self.store.get(self.table, {}).values():
            if all(r.get(c) == v for c, v in self._eq):
                r.update(patch)
        return self

    def execute(self):
        rows = list(self.store.get(self.table, {}).values())
        for c, v in self._eq:
            rows = [r for r in rows if r.get(c) == v]
        return type("R", (), {"data": rows})()


class _DB:
    def __init__(self):
        self.store = {}

    def table(self, name):
        return _Q(self.store, name)


def _reply(db, num, text):
    return bot._prospect_reply(db, num, text, text.upper().strip())


def test_personal_chats_get_no_automated_reply():
    for i, msg in enumerate(("hi", "hello", "kya hai ye?", "random text", "yes", "ok",
                             "bhai kal milte hai", "call me", "sent the photos")):
        assert _reply(_DB(), f"9190000000{i}", msg) == "", msg


def test_asking_for_asva_starts_the_funnel():
    for i, msg in enumerate(("I want to try ASVA", "asva demo chahiye", "ASVA price?",
                             "Hi ASVA", "how does asva work", "asva kaise use kare",
                             "interested in ASVA for my shop")):
        r = _reply(_DB(), f"9191111111{i}", msg)
        assert "ASVA" in r and "YES" in r, msg
        assert "14 days" in r, msg


def test_mentioning_asva_without_wanting_it_stays_silent():
    assert _reply(_DB(), "919222222220", "my nephew Asva has his exam tomorrow morning") == ""


def test_yes_after_the_pitch_hands_over():
    db, num = _DB(), "919333333333"
    assert "YES" in _reply(db, num, "I want to try ASVA")
    for word in ("hmm ok", "tell me later"):
        assert _reply(db, num, word) == ""          # never talks over a real chat
    r = _reply(db, num, "YES")
    assert "team" in r.lower() and "14 days" in r
    assert _reply(db, num, "thanks") == ""          # a human is on it now


def test_yes_words_hand_over_only_after_a_pitch():
    for i, word in enumerate(("YES", "haan", "Ha", "JOIN", "interested", "chahiye", "signup")):
        assert _reply(_DB(), f"9194444444{i}", word) == "", word
        db, num = _DB(), f"9194444445{i}"
        _reply(db, num, "I want to try ASVA")
        assert "team" in _reply(db, num, word).lower(), word


def test_asking_again_after_the_pitch_counts_as_interest():
    db, num = _DB(), "919555555555"
    _reply(db, num, "ASVA details please")
    assert "team" in _reply(db, num, "what is the asva price").lower()


def test_global_switch_off_silences_everything():
    from app.services import assistant
    db = _DB()
    assistant.set_assistant_enabled(db, False)
    assert _reply(db, "919666666666", "I want to try ASVA") == ""


def test_copy_is_english_and_has_no_dashes():
    db, num = _DB(), "919777777777"
    for r in (_reply(db, num, "I want to try ASVA"), _reply(db, num, "YES")):
        assert "—" not in r and "–" not in r
        for h in ("bhejein", "karta hai", "aapke", "humari"):
            assert h not in r.lower()


# ── Owners: commands work, personal chat is left to the founder ───────────
def test_owner_free_text_gets_no_automated_reply():
    for msg in ("hello sir", "kal milte hai", "thank you for the help", "ok"):
        assert bot._owner_fallback(msg, "english") == "", msg


def test_owner_mistyped_command_still_gets_help():
    r = bot._owner_fallback("pad ramesh 5000", "english")
    assert "PAID ramesh 5000" in r                  # the live verb, corrected
    assert "{app}" in r or "/m" in r                # and where everything else is


def test_a_typo_of_a_retired_verb_gets_no_suggestion():
    """CHECK lives in the app now. Offering "did you mean CHECK ramesh?" would
    send the owner to a reply that only tells him to open the app."""
    assert bot._suggest_command("chek ramesh", "english") == ""


# ── Self-signup: the YES creates the shop right in the chat (17 Dec 2026) ──
class _SignupDB(_DB):
    """_DB plus inserts, so the businesses / pairing_codes rows can be created."""
    def table(self, name):
        q = _Q(self.store, name)
        store = self.store

        def insert(row):
            row = dict(row, id=row.get("id") or f"{name}-{len(store.get(name, {})) + 1}")
            if name == "businesses" and any(r.get("whatsapp_number") == row["whatsapp_number"]
                                            for r in store.get(name, {}).values()):
                raise RuntimeError("duplicate key")
            store.setdefault(name, {})[row["id"]] = row
            return type("I", (), {"execute": lambda self_: type("R", (), {"data": [row]})()})()
        q.insert = insert
        return q


def _signup(monkeypatch, db, num):
    from app.services import wa_server
    monkeypatch.setattr(wa_server, "request_server", lambda db, bid: 3100)
    monkeypatch.setattr(bot.settings, "self_signup", True)
    bot._signups.clear()
    _reply(db, num, "I want to try ASVA")
    return _reply(db, num, "YES")


def test_yes_creates_the_shop_and_hands_over_everything(monkeypatch):
    db = _SignupDB()
    r = _signup(monkeypatch, db, "919876500001")
    shop = next(iter(db.store["businesses"].values()))
    assert shop["whatsapp_number"] == "919876500001" and shop["subscription_status"] == "trial"
    code = next(iter(db.store["pairing_codes"].values()))
    assert code["business_id"] == shop["id"]
    assert "TallyVoice-install.ps1" in r and "/m?login=" in r and shop["agent_token"] not in r and "14 days" in r
    assert "$env:TV_CODE='" + code["code"] + "'" in r            # the code rides in the line: nothing to type
    assert "—" not in r and "–" not in r


def test_a_number_that_is_already_a_shop_goes_to_the_team(monkeypatch):
    db = _SignupDB()
    _signup(monkeypatch, db, "919876500002")
    db.store["leads"].clear()
    assert "team" in _signup(monkeypatch, db, "919876500002").lower()


def test_not_an_indian_mobile_goes_to_the_team(monkeypatch):
    assert "team" in _signup(monkeypatch, _SignupDB(), "447700900123").lower()


def test_the_daily_cap_goes_to_the_team(monkeypatch):
    db = _SignupDB()
    monkeypatch.setattr(bot, "SELF_SIGNUPS_PER_DAY", 0)
    from app.services import wa_server
    monkeypatch.setattr(wa_server, "request_server", lambda db, bid: 3100)
    _reply(db, "919876500003", "I want to try ASVA")
    assert "team" in _reply(db, "919876500003", "YES").lower()
    assert "businesses" not in db.store
