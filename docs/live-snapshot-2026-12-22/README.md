# Live server snapshot, 22 Dec 2026

These 8 files are copies of what runs in production on the ASVA VM (`/home/server-asva/asva`) on 22 Dec 2026.
Their content matches neither the last commit on `order-desk` (db6b939) nor the uncommitted work that was
committed on `handover/2026-12-22`. Production was changed by hot-fixes that were never committed in full.

```
app/routers/license.py   app/routers/mobile.py   app/routers/mobile_ui.py
app/services/bot.py      app/services/replies.py app/services/whatsapp.py
tally_agent/agent.py     tally_agent/tally_xml.py
```

Comparison was content-only (line endings ignored). All other `.py`, `.sql` and `.html` files under `app/`,
`tally_agent/` and `migrations/` on the server match `order-desk` HEAD, except 7 files where the branch's newer
uncommitted work differs (main.py, models.py, routers/tally.py, services/cloud_api.py, ocr.py, order_match.py,
orders.py). Files only in the branch (not on the server): routers/voice.py, services/billing.py, desk.py,
order_ai.py, ratebook.py, trade.py, tally_agent/order_desk_check.py, migrations 069-071.

Task: merge each of these 8 into the branch's version by hand (diff them), so the next deploy does not undo a
production fix. Do not copy them over the branch files blindly: the branch has newer work in several of them.
