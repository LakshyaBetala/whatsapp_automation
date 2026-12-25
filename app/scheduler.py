"""APScheduler setup - runs in-process inside the FastAPI app.

Three recurring jobs (all in the configured timezone):
  - EOD 9pm digest      -> jobs.eod_digest.run
  - Reminder sweep      -> jobs.reminder_sweep.run   (mid-morning)
  - Supabase keep-alive -> jobs.keepalive.ping       (free tier pauses after 7d idle)
"""
from __future__ import annotations

import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.config import settings
from app.db import get_client
from app.jobs import (eod_digest, keepalive, monitor, onboarding_nudge,
                      outbox_sweep, promise_followup, reminder_checkpoint,
                      reminder_sweep, server_outbox, subscription_check,
                      bill_notice_sweep, pay_assist)
from app.services import monitoring

log = logging.getLogger(__name__)

_scheduler: AsyncIOScheduler | None = None


async def _pay_signal_expiry() -> None:
    import asyncio
    from app.db import get_client
    from app.services import pay_signals
    await asyncio.to_thread(pay_signals.expire, get_client())


def _tracked(name: str, fn):
    """Wrap a scheduler job so every run stamps job_heartbeats (ok/fail). Lets
    the health center show 'reminder sweep ran 4 min ago' and alert if a job
    goes quiet. The job's own error handling is unchanged; we just record."""
    async def _wrapped():
        ok = True
        try:
            await fn()
        except Exception:
            ok = False
            log.exception("Scheduled job %s failed", name)
        finally:
            db = get_client()
            if db is not None:
                monitoring.stamp_job(db, name, ok=ok)
    return _wrapped


def start() -> AsyncIOScheduler:
    global _scheduler
    if _scheduler is not None:
        return _scheduler

    sched = AsyncIOScheduler(timezone=settings.timezone)
    # A CronTrigger made by hand ignores the line above and uses the server's own clock (UTC): "10 am" went at 10:30.

    # Runs hourly: each business sends once its own digest_hour is reached
    # (owner sets it from the bot with "DIGEST 9PM"); per-day dedup inside.
    if settings.enable_eod_digest:
        sched.add_job(
            _tracked("eod_digest", eod_digest.run),
            CronTrigger(minute=settings.eod_digest_minute, timezone=settings.timezone),
            id="eod_digest",
            replace_existing=True,
            misfire_grace_time=3600,
        )
    else:
        log.info("EOD digest DISABLED (ENABLE_EOD_DIGEST=false)")

    # Runs every hour (at :minute). Each business only sends once its own
    # reminder_hour is reached; per-bill dedup keeps every reminder to one
    # send/day. Hourly (not daily) so a laptop that was off at the send hour
    # still catches up the next hour it is on. See jobs/reminder_sweep.py.
    if settings.enable_reminder_sweep:
        sched.add_job(
            _tracked("reminder_sweep", reminder_sweep.run),
            CronTrigger(minute=settings.reminder_sweep_minute, timezone=settings.timezone),
            id="reminder_sweep",
            replace_existing=True,
            misfire_grace_time=3600,
        )
    else:
        log.info("Reminder sweep DISABLED (ENABLE_REMINDER_SWEEP=false)")

    # Morning checkpoint: an hour before each business's reminder_hour, preview
    # today's reminder list to the owner so they can HOLD anyone already paid.
    # Hourly; each business fires once/day at its own checkpoint hour (dedup via
    # checkpoint_date). Rides on the same deployment as the sweep.
    if settings.enable_reminder_checkpoint and settings.enable_reminder_sweep:
        sched.add_job(
            _tracked("reminder_checkpoint", reminder_checkpoint.run),
            CronTrigger(minute=settings.reminder_sweep_minute, timezone=settings.timezone),
            id="reminder_checkpoint",
            replace_existing=True,
            misfire_grace_time=3600,
        )

    # Phone alerts: the morning list, the evening result, the salesman's stops. Three minutes after the checkpoint,
    # which makes the list. Only phones that asked for them (push_subs).
    from app.jobs import phone_alerts
    sched.add_job(
        _tracked("phone_alerts", phone_alerts.run),
        CronTrigger(minute=(settings.reminder_sweep_minute + 3) % 60, timezone=settings.timezone),
        id="phone_alerts",
        replace_existing=True,
        misfire_grace_time=1800,
    )

    # Promise-to-Pay follow-up: hourly, resume reminders for a promise whose day
    # arrived unpaid (or mark it kept if the receipt cleared the bills). Rides on
    # the same deployment as the reminder sweep.
    if settings.enable_promise_capture and settings.enable_reminder_sweep:
        sched.add_job(
            _tracked("promise_followup", promise_followup.run),
            CronTrigger(minute=settings.reminder_sweep_minute, timezone=settings.timezone),
            id="promise_followup",
            replace_existing=True,
            misfire_grace_time=3600,
        )

    # Subscription lifecycle: warn before expiry, flip to grace/suspended.
    if settings.enable_subscription_check:
        sched.add_job(
            _tracked("subscription_check", subscription_check.run),
            CronTrigger(hour=9, minute=0, timezone=settings.timezone),
            id="subscription_check",
            replace_existing=True,
            misfire_grace_time=3600,
        )
    else:
        log.info("Subscription check DISABLED (ENABLE_SUBSCRIPTION_CHECK=false)")

    # Outbox: deliver bot-queued customer sends from the SHOP number. Every
    # minute; each run paces sends 12-40s apart and stops early if the shop
    # WhatsApp is offline (the queue simply waits).
    if settings.enable_outbox_send:
        sched.add_job(
            _tracked("outbox_sweep", outbox_sweep.run),
            IntervalTrigger(seconds=60),
            id="outbox_sweep",
            replace_existing=True,
            max_instances=1,       # never overlap two sweeps (double-send risk)
            coalesce=True,
            misfire_grace_time=55,
        )
    else:
        log.info("Outbox send DISABLED (ENABLE_OUTBOX_SEND=false)")

    # Outbox stale-expiry: cap the queue at EXPIRE_HOURS even while a shop laptop
    # is OFF for days (its own pull-time expiry can't run then). Expires only -
    # never sends - so it belongs on the queuing host (send_via_outbox=true, the
    # VPS) and is safe there even though delivery is disabled. Runs every 15 min.
    if settings.send_via_outbox or settings.enable_outbox_send:
        sched.add_job(
            _tracked("outbox_expiry", outbox_sweep.expire_stale),
            IntervalTrigger(minutes=15),
            id="outbox_expiry",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=300,
        )

    # Shop WhatsApp on the server: deliver the queue of shops whose WhatsApp
    # runs here (wa_service/manager.js), exactly as a laptop would, plus an
    # hourly cap per number. Every minute; never two runs at once (double-send
    # risk). A no-op when no shop has moved to the server.
    sched.add_job(
        _tracked("server_outbox", server_outbox.run),
        IntervalTrigger(seconds=60),
        id="server_outbox",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=55,
    )

    # New bills to customers 5-10 minutes after sync (merged per customer, quiet
    # at night): every minute, never two runs at once.
    sched.add_job(
        _tracked("bill_notices", bill_notice_sweep.run),
        IntervalTrigger(seconds=60),
        id="bill_notices",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=55,
    )

    # A customer tapped Pay and nothing arrived: offer help once, 15 minutes
    # later, inside the send window. It is a customer-facing shop message, so it
    # belongs with the reminder sweep: on this host the send is queued to the
    # outbox and server_outbox delivers it from the shop's own number.
    if settings.enable_reminder_sweep:
        sched.add_job(
            _tracked("pay_assist", pay_assist.run),
            IntervalTrigger(minutes=5),
            id="pay_assist",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=120,
        )

    # Onboarding nudge: chase paired-but-never-synced shops to finish setup before
    # their code lapses. Owner-facing (goes from the bot number), so it rides with
    # the EOD digest deployment. Hourly; each shop nudged at most once.
    if settings.enable_eod_digest:
        sched.add_job(
            _tracked("onboarding_nudge", onboarding_nudge.run),
            CronTrigger(minute=20, timezone=settings.timezone),
            id="onboarding_nudge",
            replace_existing=True,
            misfire_grace_time=1800,
        )

    # Health watchdog: build the snapshot, check the bot WhatsApp, and email the
    # operator about anything that needs attention (server/bot/shop WhatsApp
    # down, stuck queues, high failure rate). Runs on the HOST only.
    if settings.enable_monitor:
        sched.add_job(
            monitor.run,
            IntervalTrigger(minutes=max(1, settings.monitor_interval_min)),
            id="monitor",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
            misfire_grace_time=120,
        )
    else:
        log.info("Monitor watchdog DISABLED (ENABLE_MONITOR=false)")

    # Ping ourselves so the Supabase free project never idles into a pause.
    # Daily: "tapped Pay" signals nobody has seen money for become history
    # ("nothing seen in 3 days") so the Expected list never goes stale.
    sched.add_job(
        _tracked("pay_signal_expiry", _pay_signal_expiry),
        CronTrigger(hour=3, minute=20, timezone=settings.timezone),
        id="pay_signal_expiry",
        replace_existing=True,
        misfire_grace_time=3600,
    )

    sched.add_job(
        keepalive.ping,
        CronTrigger(hour="*/6", timezone=settings.timezone),  # every 6 hours
        id="keepalive",
        replace_existing=True,
    )

    sched.start()
    _scheduler = sched
    log.info(
        "Scheduler started: EOD %02d:%02d, reminders hourly at :%02d "
        "(each business sends at its own reminder_hour) (%s)",
        settings.eod_digest_hour,
        settings.eod_digest_minute,
        settings.reminder_sweep_minute,
        settings.timezone,
    )
    return sched


def shutdown() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
