"""Application settings, loaded from environment / .env."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # --- Supabase ---
    supabase_url: str = ""
    supabase_service_key: str = ""
    supabase_db_url: str = ""

    # --- AiSensy ---
    aisensy_api_key: str = ""
    aisensy_api_base: str = "https://backend.aisensy.com"
    aisensy_webhook_secret: str = ""

    # --- Meta WhatsApp Cloud API: Embedded Signup v4 (app/services/meta_signup.py) ---
    # All empty = the "Connect WhatsApp" page says it is not set up yet.
    meta_app_id: str = ""
    meta_app_secret: str = ""          # also verifies X-Hub-Signature-256 on /webhooks/meta
    meta_config_id: str = ""           # Facebook Login for Business configuration ID
    meta_graph_version: str = "v27.0"
    # ASVA's own system user, given MANAGE on each shop's WhatsApp account at signup
    # so later sends use ASVA's token and no shop token is ever stored.
    meta_system_user_id: str = ""
    meta_system_user_token: str = ""
    # OFF until the Cloud API send/receive transport exists. Meta disables
    # unofficial integrations when a number onboards, so connecting a live shop
    # now would cut its current (Baileys) sending and replies.
    meta_signup_enabled: bool = False

    # --- OpenWA (WhatsApp Node microservice, wa_service/ - port 3001) ---
    openwa_url: str = "http://localhost:3001"
    # Optional SECOND wa_service session (our company/platform number) used
    # for owner-facing messages: digest, alerts, renewal notices. Empty =
    # everything goes through the shop's own number.
    platform_wa_url: str = ""
    # Where an OWNER's support request (TEAM <msg>) is forwarded (your product
    # team's WhatsApp number). Empty = the bot just acknowledges. Customer
    # issues are forwarded to their own shop owner, not here.
    product_team_number: str = ""
    # The ASVA assistant number an owner messages (the bot device on :3002). Shown
    # in the onboarding tour ("message this from your number"). Configurable so a
    # different deployment can point at its own bot number.
    asva_bot_number: str = "9344110272"

    # --- App ---
    app_env: str = "development"
    # Release version of THIS build. The desktop app now updates itself through
    # the /updates feed (electron-updater), so the shop app's ONLY update notice
    # is the in-app "Restart to update" bar. Keep this in step with the shipped
    # app version so the older app_releases dashboard banner stays quiet (it
    # fires only when app_releases > this) and shops never see two notices.
    app_version: str = "2.2.10"
    # The oldest desktop build the fleet still supports. A build below this is too
    # old to update itself (it predates the electron-updater), so the heartbeat
    # flags it `below_min` and the app shows a blocking "download the latest"
    # bar - the only way to recover a stranded old build. Keep this at or below
    # the first version that shipped the self-updater; raising it above a healthy
    # in-field build would nag those shops for no reason (the bar is a nudge, never
    # a brick). 1.8.0 = the first userData/auto-update build; anything older
    # (e.g. the pre-updater 1.4.x) must be reinstalled once.
    app_min_version: str = "1.8.0"
    timezone: str = "Asia/Kolkata"
    tally_agent_token: str = "change-me"
    webhook_verify_token: str = "change-me"          # Meta webhook GET handshake
    public_base_url: str = "http://localhost:8000"
    # The public marketing site can be hosted separately (free static host) while
    # this app runs the API/dashboard/downloads. On the i3 app set
    # SERVE_MARKETING=false so the app domain (app.tryasva.com) redirects
    # marketing paths to the static site and is not indexed (no duplicate SEO).
    serve_marketing: bool = True
    marketing_url: str = "https://tryasva.com"   # where the static website lives
    # Ops secret for subscription/renewal actions (POST /license/renew). The
    # CLIENT never renews itself - only you, the operator, with this key. Set
    # ADMIN_API_KEY in .env; while it stays empty, all ops endpoints refuse.
    admin_api_key: str = ""
    # Shared secret for wa_service's own HTTP API (x-asva-key). The bot host is
    # reachable from the internet through its Cloudflare tunnel, and every
    # wa_service route can send WhatsApp as that number, log the session out, or
    # hand out a fresh pairing QR - so it must be authenticated there. Blank
    # keeps a shop's local wa_service working unchanged.
    wa_api_key: str = ""
    # Shop WhatsApp on the server: each shop process listens on 127.0.0.1 at a
    # port from here upwards (wa_service/manager.js starts them).
    wa_shops_base_port: int = 4101
    wa_server_hourly_cap: int = 30   # ban safety: sends per shop number per hour
    # 30-day billing cycle: one paid "month" = this many days.
    subscription_cycle_days: int = 30
    # Folder the website serves the downloadable shop app from (put ASVA_shop.zip
    # here on the host). Relative to where the backend runs (C:\ASVA).
    downloads_dir: str = "downloads"
    # Days AFTER expiry that sends still go (owner is warned) before the account
    # is suspended. Like a paid app: pay -> access continues; lapse -> a short
    # grace, then cut off. Max 3.
    subscription_grace_days: int = 3
    trial_days: int = 14             # new shops: full features for 14 days from their start day
    # A prospect who says YES to the pitch on the ASVA number gets a trial shop, a setup code and
    # the phone app right in that chat (no wait for the team). SELF_SIGNUP=false: hand over instead.
    self_signup: bool = True
    # GST added to yearly-plan payments. 0 until Almmatix LLP has its GSTIN - GST
    # may not be collected before registration. Then set GST_RATE_PCT=18.
    gst_rate_pct: int = 0
    # Free pilot: while today <= this date (YYYY-MM-DD), EVERY business is treated
    # as active on the Pro tier - no suspension, no plan-limit block, no renewal
    # nagging. Matches the public "free pilot till 30 Sep 2026" promise. Set to ""
    # to switch billing back on. This is the single global free switch.
    free_pilot_until: str = "2026-09-30"
    # Direct-UPI billing: where shops pay you. When set, renewal notices carry
    # the amount + this UPI id + a tap-to-pay upi:// link, so "pay directly"
    # feels hands-off. You confirm payment and click Renew in the Command Center.
    operator_upi_id: str = ""            # e.g. yourname@okhdfc
    operator_upi_name: str = "ASVA"      # payee name shown in the UPI app

    # --- Sending safety ---
    # Max customer reminders per business per day. Backlog drips out over
    # following days - protects a fresh WhatsApp session from bulk-send
    # ban patterns and customers from a day-1 blast.
    daily_reminder_cap: int = 25
    # A party owing less than this gets no automatic reminder: Rs 3 of rounding
    # or TDS left in Tally is not worth "Rs 3 outstanding (40 days overdue)".
    # The owner can still send one by hand (Send Now / REMIND).
    min_reminder_amount: int = 100
    # A clear dispute reply pauses that customer's reminders this long while the
    # owner sorts it out (CHASE resumes sooner).
    dispute_hold_days: int = 7
    # Randomised gap (seconds) between consecutive sends in a sweep so traffic
    # looks human, not a burst. Keep the window wide; the daily cap bounds total.
    send_gap_min_s: float = 12.0
    send_gap_max_s: float = 40.0
    # Dormancy guard: if a shop's ASVA app hasn't checked in (last_seen) for this
    # many days, send NOTHING for it - no customer reminders AND no owner digest
    # or morning checkpoint - until the owner opens ASVA again (which refreshes
    # last_seen via the heartbeat). Stops a shop that walked away from silently
    # blasting stale reminders days later. 0 disables the guard.
    dormant_pause_days: int = 4

    # --- Scheduling ---
    eod_digest_hour: int = 22   # 10 PM IST - owner's end-of-day summary via the bot
    eod_digest_minute: int = 0
    reminder_sweep_hour: int = 10
    reminder_sweep_minute: int = 0

    # --- Selective job control (per-deployment) ---
    # Bot host sets ENABLE_REMINDER_SWEEP=false (reminders go from the shop number).
    # Father's laptop sets ENABLE_EOD_DIGEST=false (digest comes from the bot number).
    enable_eod_digest: bool = True
    enable_reminder_sweep: bool = True
    enable_subscription_check: bool = True

    # --- Cross-laptop send queue (wa_outbox) ---
    # Rule: a PARTY only ever hears from the SMB owner's own shop number, never
    # the bot number. The bot deployment sets SEND_VIA_OUTBOX=true so its
    # customer-facing sends (REMIND/MSG/BILL/PAID confirm) are queued in
    # Supabase; the shop deployment (ENABLE_OUTBOX_SEND=true) delivers the
    # queue from the shop number every minute. Owner-facing sends (digest,
    # alerts, bot replies) stay direct on the bot number.
    send_via_outbox: bool = False       # true ONLY on the bot laptop
    enable_outbox_send: bool = True     # false ONLY on the bot laptop

    # --- Send window (quiet hours) for CUSTOMER-facing queued sends ---
    # The queue waits while the shop laptop is off, so without a window a laptop
    # switched on at 11pm would deliver a whole day's reminders at midnight:
    # rude to the customer and a textbook WhatsApp ban signal. Queued sends only
    # leave between these hours (shop-local, settings.timezone); outside them the
    # queue simply waits. Owner-facing sends (digest/alerts) are NOT affected -
    # they go from the bot number and keep their own schedule.
    # Automated reminders only leave in this window (shop-local). Send Now and a
    # freshly-made bill are PRIORITY (see wa_outbox.priority) and bypass it - they
    # go out whenever the owner asks, day or night.
    enforce_send_window: bool = True
    send_window_start_hour: int = 9      # inclusive (9 AM)
    send_window_end_hour: int = 20       # exclusive (last send before 8 PM)

    # --- Morning pre-reminder checkpoint (Option A: hold + nudge, never mark paid) ---
    # Before the sweep sends, ASVA messages the owner today's reminder list so they
    # can HOLD anyone who already paid (reply PAID <n|name>). Fires this many hours
    # before each business's reminder_hour, giving the owner a window to reply.
    enable_reminder_checkpoint: bool = True
    checkpoint_lead_hours: int = 1
    # The morning list and the evening summary live in the owner app; the two WhatsApp messages stop for a shop
    # that opened the app in the last 2 days (and come back by themselves when it stops opening it).
    owner_daily_in_app: bool = True

    # --- Promise-to-Pay + reply capture (v1: text-first) ---
    # When a customer replies to a reminder, ASVA reads it. A payment claim or a
    # promised date HOLDS that party's reminders (grace / until the date), then
    # auto-resumes if unpaid, so a false claim never buys permanent silence. The
    # owner is nudged to record real payments in Tally; ASVA never writes Tally.
    enable_promise_capture: bool = True
    # A reminder due shortly before a customer's usual pay days (from their
    # Tally receipts, services/rhythm.py) waits and goes the day before them.
    # PAY_DAY_TIMING=false switches it off without a deploy.
    pay_day_timing: bool = True
    promise_grace_days: int = 3            # hold length for a bare "paid" (no date)
    promise_max_hold_days: int = 30        # cap: no promise silences reminders longer
    # Below this classifier confidence (or for dispute/unclear), do NOT auto-hold;
    # forward the reply to the owner instead. Keeps a misread from silencing a debt.
    promise_confidence_threshold: float = 0.6

    # --- Monitoring + email alerts (operator health center) ---
    # The watchdog job builds a health snapshot every few minutes and emails the
    # operator when something needs attention (server/bot/shop WhatsApp down,
    # sends failing, queue backing up). Empty SMTP = alerts are still recorded +
    # shown in /ops, just not emailed. Gmail: host smtp.gmail.com, port 587, and
    # an APP PASSWORD (not the account password).
    enable_monitor: bool = True
    monitor_interval_min: int = 5          # how often the watchdog runs
    alert_email_to: str = ""               # where alerts are mailed (you)
    alert_email_from: str = ""             # usually the same gmail address
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_pass: str = ""                    # Gmail APP password
    # --- Email reminders to shops' customers (app/services/mailer.py) ---
    # Sent from ASVA's mail domain with the shop's name and Reply-To; any SMTP provider (SES, ZeptoMail, Brevo).
    # Off until mail_from is set. The domain needs SPF + DKIM records at the provider, or mail goes to spam.
    mail_from: str = ""                    # e.g. reminders@mail.tryasva.com
    mail_smtp_host: str = ""
    mail_smtp_port: int = 587
    mail_smtp_user: str = ""
    mail_smtp_pass: str = ""
    # Fernet key that locks each shop's own mailbox password (migration 078, routers/mailbox.py). Without it a shop
    # cannot connect its own e-mail. Changing it means every shop connects again.
    mailbox_key: str = ""
    sentry_dsn: str = ""                   # optional: set to send swallowed errors to Sentry
    # Thresholds for what counts as "needs attention".
    offline_alert_min: int = 20            # shop agent silent this long = offline
    dead_shop_alert_h: int = 24            # silent (or never seen) this long = dying, emailed
    tally_stale_hold_h: int = 72           # no Tally sync this long = hold reminders (0 = off)
    tally_stale_ack_h: int = 48            # how long the owner's 'chase anyway' answer stands
    wa_pair_window_min: int = 15           # an UNLINKED shop's session runs only this long after it is asked for
    wa_down_alert_min: int = 15            # a WhatsApp session down this long
    outbox_backlog_alert: int = 25         # this many queued+aging = stuck
    fail_rate_alert_pct: int = 40          # today's failed/attempted above this

    # --- AI (optional) ---
    gemini_api_key: str = ""
    # Reply classification model on the AI Studio key (thinking switched off in
    # the request). The key is the FALLBACK: its free tier is 20 requests/day.
    gemini_intent_model: str = "gemini-2.5-flash"
    # Vertex AI (primary): billed to the Google Cloud account, keyless on the
    # GCP VM through its attached service account. Empty project = skip Vertex.
    vertex_project: str = ""
    vertex_location: str = "global"
    vertex_model: str = "gemini-2.5-flash-lite"        # replies: fast, cheapest
    vertex_vision_model: str = "gemini-2.5-flash"      # screenshots and bill photos
    anthropic_api_key: str = ""

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() in ("production", "prod")

    @property
    def supabase_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_service_key)

    @property
    def aisensy_configured(self) -> bool:
        return bool(self.aisensy_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
