"""How each trade prices and counts, so the Rate Book and the order reader do
the right thing for a jeweller as well as for an electricals wholesaler.

The Rate Book (ratebook.py) was measured on an electricals shop: a list rate
that holds for weeks, a customer discount per brand, and free goods when more
is shipped than billed. That is right for most distribution trades and wrong
for some:

  - Jewellery, bullion, grain, steel: the rate moves DAILY. Quoting yesterday's
    gold rate from an old invoice is a real loss, so in those trades a rate is
    only quoted from a bill made today; otherwise the line waits for the owner
    to type today's rate, with the last one shown beside the box.
  - Jewellery: shipped vs billed is gross vs net weight (stones taken off), not
    free goods, so it is never shown as a scheme.

Two safeguards do not depend on the owner picking the right trade:
  - any item whose own list rate changed on most of its recent billing days is
    treated as daily-priced (ratebook.volatile), whatever the trade: copper
    wire in an electricals shop, or a jeweller who left the trade as "other";
  - the order reader learns each shop's units from its own item master, so
    "gms", "ct" or a shop's own spelling of packets is read as a quantity.

Credit days per trade live in app/models.py (CATEGORY_CREDIT_DAYS); this module
only adds how the trade prices. Unknown or missing trade = the common case.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Profile:
    # Days a list rate from an invoice stays quotable. 0 = only a bill made today.
    fresh_days: int = 90
    # What "shipped more than billed" means on this trade's invoices:
    # "free_goods" (10+1 schemes) or "net_weight" (gross less stones) or "none".
    qty_gap: str = "free_goods"
    # Measures that count as a quantity anywhere in a line, not only at the
    # start ("chain 10 gm" is a quantity in a jewellery shop; "wire 90 mtr" is
    # a size in an electricals one).
    measures_anywhere: bool = False


DEFAULT = Profile()
PROFILES: dict[str, Profile] = {
    "electricals": DEFAULT,
    "electronics": DEFAULT,
    "hardware": DEFAULT,
    "auto_parts": DEFAULT,
    "fmcg": Profile(fresh_days=60),
    "pharma": DEFAULT,
    "textiles": DEFAULT,
    "agri_inputs": DEFAULT,
    # Commodity-linked: reprices weekly, sometimes daily.
    "chemicals": Profile(fresh_days=30),
    "building_materials": Profile(fresh_days=7),
    # Daily rate trades.
    "food_grains": Profile(fresh_days=0, qty_gap="none", measures_anywhere=True),
    "jewellery": Profile(fresh_days=0, qty_gap="net_weight", measures_anywhere=True),
    "other": DEFAULT,
}


def profile(category: str | None) -> Profile:
    return PROFILES.get((category or "other").strip().lower(), DEFAULT)


_cache: dict[str, tuple[float, str | None]] = {}
_TTL = 600.0


def category_of(db, business_id: str) -> str | None:
    """The shop's trade, cached ten minutes: it is read on every order and
    changes about once in a shop's life. None when unset or unreadable."""
    hit = _cache.get(business_id)
    if hit and time.monotonic() - hit[0] < _TTL:
        return hit[1]
    cat = None
    try:
        r = (db.table("businesses").select("category").eq("id", business_id)
             .limit(1).execute()).data or []
        cat = (r[0].get("category") or None) if r else None
    except Exception:
        log.debug("category read failed (business %s)", business_id, exc_info=True)
    _cache[business_id] = (time.monotonic(), cat)
    return cat


def for_business(db, business_id: str) -> Profile:
    return profile(category_of(db, business_id))
