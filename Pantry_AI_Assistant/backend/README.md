# Pantry Pal backend: one service for WhatsApp and the mobile apps

Pantry Pal helps a household track what's in the pantry, fridge and freezer and waste less of it.
This backend serves every front end from the same services and the same database:

- **WhatsApp bot** (live): the `/webhook` endpoint for the WhatsApp Cloud API.
- **Android and iPhone apps** (planned): the REST API under `/api/v1`, documented at `/docs`
  (OpenAPI spec at `/openapi.json`, which the apps can generate their clients from).

A person is one account whichever front end they use. Someone who chats on WhatsApp and later installs the
app signs in with the same phone number and sees the same household pantry. See
[../docs/multi-frontend-design.md](../docs/multi-frontend-design.md) for the design.

On WhatsApp people can:

- **Scan**: send a photo of a barcode (several at once is fine). The product comes from Open Food Facts.
  If there's no barcode (fruit, a date label), Claude reads the photo instead.
- **Track**: `list`, `fridge`, `expiring`, `used 3`, `tossed 3`, `exp 3 12/20`, `move 3 freezer`, `add milk exp 12/20 fridge`.
- **Alerts**: a daily digest of expired and soon-to-expire items at each person's local hour (`digest at 7`, `digest off`).
- **Tips**: ask anything about storage or cooking ("what can I cook tonight?"). Claude answers using what is
  about to expire, and declines anything that isn't a pantry or kitchen topic.
- **Household**: `invite` gives a code; family members send `join CODE` to share one pantry.
- **Waste stats**: `stats` shows used vs tossed this month.

## Design notes

| Concern | How it's handled |
|---|---|
| Webhook security | `X-Hub-Signature-256` HMAC check with the app secret on every POST; GET verify token handshake |
| Meta retries | Each message ID is stored and handled once |
| Fast acknowledgements | Webhook returns 200 immediately; work happens in the background |
| Billing and noise | Messages from one person within `BATCH_WINDOW_SECONDS` get **one** combined reply, so 5 scans = 1 reply |
| Several numbers (+1, +91) | Replies and digests go out from the phone number ID that received the message. Each number has its own time zone, date order (12/20 vs 20/12) and template language in `PHONE_NUMBERS` |
| Digest outside 24h window | Free-form text inside the customer service window, the approved Utility template outside it |
| AI scope | System prompt limits Claude to pantry, storage, food safety and cooking; refusals get a polite one-liner |
| Expiry dates | Printed date if given; otherwise a conservative estimate by category and location, labelled "est." |

Stack: Python 3.11+, FastAPI, SQLAlchemy (SQLite locally, Postgres in production), zxing-cpp for barcodes,
APScheduler for the hourly digest check, PyJWT for app sign-in, Claude (`claude-opus-5-5`) for tips and photo reading.

```
pantry/
  main.py              builds the app: WhatsApp webhook + /api/v1 + digest scheduler
  config.py            settings from env / .env
  core/                channel-agnostic domain: no WhatsApp, HTTP or chat formatting in here
    db.py              models: users, identities (per channel), devices, households, items, auth tables
    users.py           accounts, phone numbers, linking WhatsApp and app logins to one person
    inventory.py       add / list / use / toss / move / rename items, expiring, monthly stats
    households.py      invite codes and joining a family pantry
    scanning.py        photo or barcode -> product candidates (barcode, Open Food Facts, Claude vision)
    assistant.py       Claude Q&A and photo reading; reply style per channel
    digest.py          daily expiry digest, handed to the notification router
    notify.py          Notifier interface and router (app push, WhatsApp, or both, per person)
    barcode.py, products.py, dates.py, shelf_life.py
  channels/
    whatsapp/          the WhatsApp front end
      webhook.py       signature check, retry dedupe, payload parsing
      conversation.py  chat commands ("used 3", "add milk ...") mapped onto core services
      formatting.py    *bold*, emoji and #numbers for chat replies
      batcher.py       one reply per burst of messages
      client.py        Cloud API client (text, templates, login codes, media)
      notifier.py      digest by text in the 24h window, template outside it
    push.py            app push notifications (PushSender interface; FCM plugs in here)
  api/                 the mobile app front end
    auth.py            phone + one-time code sign-in, access and refresh tokens
    routes.py          /me, /items, /products, /scan, /household, /assistant/chat, /devices
    schemas.py         request and response models
```

## Mobile app API (v1)

All routes except `/auth/*` need `Authorization: Bearer <access_token>`.

| Method and path | What it does |
|---|---|
| `POST /api/v1/auth/otp/request` `{phone}` | Sends a 6 digit code to that number on WhatsApp |
| `POST /api/v1/auth/otp/verify` `{phone, code, timezone?, date_order?, name?}` | Returns `access_token` (30 min), `refresh_token` (60 days) and the user |
| `POST /api/v1/auth/refresh`, `POST /api/v1/auth/logout` | Rotate or end a session |
| `GET` / `PATCH /api/v1/me` | Profile, time zone, date order, digest hour, `digest_channel` (auto, whatsapp, push, both) |
| `GET /api/v1/items?location=&status=` | Household items (active, used or wasted) |
| `POST /api/v1/items`, `GET` / `PATCH /api/v1/items/{id}` | Add, read, rename, move, change quantity or expiry |
| `POST /api/v1/items/{id}/used`, `/tossed`, `/restore` | Close an item, or undo |
| `GET /api/v1/items/expiring?days=`, `GET /api/v1/stats` | Expired and use-soon lists, monthly used vs tossed |
| `GET /api/v1/products/{barcode}` | Look up a barcode the app scanned live with the camera |
| `POST /api/v1/scan` (multipart `image`) | Barcode or product read from a photo; returns candidates to confirm, then `POST /items` |
| `GET /api/v1/household`, `POST /api/v1/household/join` `{code}` | Invite code and members; join a family pantry |
| `POST /api/v1/assistant/chat` `{message}` | Storage and cooking help using the household's pantry |
| `POST /api/v1/devices`, `DELETE /api/v1/devices/{token}` | Register or remove a push token |

The app should scan barcodes on the phone (ML Kit on Android, VisionKit / AVFoundation on iOS) and call
`/products/{barcode}`; that is faster and cheaper than uploading photos. `/scan` is for products without a
barcode or when the live scan fails.

### Login code template

App sign-in codes go out on WhatsApp, so no SMS provider is needed to start. Create a template in WhatsApp
Manager: name `pantry_login_code`, category **Authentication**, with the **Copy code** button. Meta
supplies the body text. For local testing set `OTP_DEV_LOG=true` to print codes in the server log instead.
People without WhatsApp would need an SMS sender (for example Twilio Verify) behind the same
`LoginCodeSender` interface in `api/auth.py`.

## Run it locally with the Meta test number

1. **Install**
   ```bash
   python3 -m venv .venv && source .venv/bin/activate
   pip install -r requirements-dev.txt
   pytest            # 28 tests, no network or keys needed
   ```
2. **Configure**: `cp .env.example .env` and fill it in on your own machine. Don't paste these values into chat.
   - `WHATSAPP_TOKEN`: the temporary token from WhatsApp > API Setup (24h), later your permanent System User token.
   - `WHATSAPP_APP_SECRET`: App settings > Basic > App secret.
   - `WHATSAPP_VERIFY_TOKEN`: any random string you make up.
   - `PHONE_NUMBERS`: put the test number's **Phone number ID** (from API Setup) as the key.
   - Claude: run `ant auth login` (browser sign-in, no key to copy), or set `ANTHROPIC_API_KEY` in `.env`.
3. **Start the server**
   ```bash
   uvicorn pantry.main:app --port 8000
   ```
4. **Expose it** with a tunnel so Meta can reach it, e.g. `cloudflared tunnel --url http://localhost:8000`
   or `ngrok http 8000`. Copy the https URL.
5. **Connect the webhook** in Meta: WhatsApp > Configuration > Webhook.
   Callback URL `https://<tunnel>/webhook`, verify token = your `WHATSAPP_VERIFY_TOKEN`. Click Verify and save,
   then **subscribe to the `messages` field**.
6. **Test**: from a phone you added as a test recipient, send `hi` to the test number, then a barcode photo.

## Daily digest template

Outside the 24 hour window WhatsApp only allows approved templates. Create one in WhatsApp Manager >
Message templates:

- Name: `pantry_expiry_digest`, category **Utility**, language English (`en_US`; use `en` for India if you prefer)
- Body:
  ```
  Your pantry check: {{1}} item(s) expire soon ({{2}}) and {{3}} item(s) have expired ({{4}}). Reply LIST to see everything.
  ```
- Sample values: `2`, `Milk, Spinach`, `1`, `Yogurt`

Until it's approved, digests only reach people who messaged the bot in the last 24 hours.

## Production checklist

- Host on any container platform (Render, Railway, Fly.io, Cloud Run) with the `Dockerfile`. Run **one** worker,
  because the reply batcher keeps per-person buffers in memory (move them to Redis to scale out).
- Use Postgres: `pip install "psycopg[binary]"`, `DATABASE_URL=postgresql+psycopg://...`.
- Replace the temporary token with a permanent System User token.
- Add the +1 and +91 numbers to `PHONE_NUMBERS` when they're registered. Nothing else changes.
- Set a strong `JWT_SECRET` before the app goes live, and get the `pantry_login_code` template approved.
- Before the app launches: plug a Firebase Cloud Messaging sender into `channels/push.py` (FCM delivers to
  both Android and iOS), add Alembic migrations, and put per-IP rate limits on `/api/v1/auth/*` at the proxy.
