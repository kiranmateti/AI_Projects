# Run Pantry AI Assistant locally (phase 0)

Phase 0 proves the whole loop on your Mac: a WhatsApp message reaches the webhook, is checked and queued, and the worker replies with a greeting. There is no AI yet.

## 1. Fill in your settings

```bash
cd Pantry_AI_Assistant
cp .env.example .env
```

Open `.env` and fill in at least:

| Setting | Where to find it |
| --- | --- |
| `POSTGRES_PASSWORD` | Any strong password you choose |
| `WHATSAPP_VERIFY_TOKEN` | Any random string you choose; you enter the same value in Meta |
| `WHATSAPP_APP_SECRET` | Meta app > App settings > Basic > App secret |
| `WHATSAPP_ACCESS_TOKEN` | Meta app > WhatsApp > API Setup (the temporary token lasts 24 hours) |
| `WHATSAPP_PHONE_NUMBER_ID` | Meta app > WhatsApp > API Setup |
| `WHATSAPP_BUSINESS_ACCOUNT_ID` | Meta app > WhatsApp > API Setup |

The AI, Sarvam and Langfuse settings can stay blank until phase 2. `.env` is ignored by git, so it never leaves your Mac.

## 2. Start everything

```bash
docker compose up --build
```

This starts PostgreSQL (with pgvector), Redis, runs the database migrations once, then starts the API, the worker and the scheduler. Check it in a browser: <http://localhost:8000/health/ready> should show `{"status":"ready"}`.

The Metabase admin dashboard is optional for now: `docker compose --profile admin up`.

## 3. Open the tunnel

In a second terminal, using the free fixed domain from your ngrok dashboard:

```bash
ngrok http --url=YOUR-DOMAIN.ngrok-free.app 8000
```

## 4. Connect the webhook in Meta

1. Meta app > WhatsApp > Configuration > Webhook > Edit.
2. Callback URL: `https://YOUR-DOMAIN.ngrok-free.app/webhooks/whatsapp`
3. Verify token: the same value as `WHATSAPP_VERIFY_TOKEN`.
4. Click **Verify and save**, then subscribe to the **messages** field.

## 5. Test it

From the phone you added as a test recipient, send "hi" to the test number. You should get the greeting back within a few seconds. Watch what happens with:

```bash
docker compose logs -f api worker
```

If there is no reply: a 403 in the api log means the app secret or verify token does not match; a 401 from graph.facebook.com in the worker log means the access token has expired (temporary tokens last 24 hours). Failed sends are retried 3 times.

## 6. Stop

`Ctrl+C`, or `docker compose down`. Your data stays in a Docker volume; `docker compose down -v` deletes it.

## Run the tests

No keys or running services are needed:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

## WhatsApp templates to submit now

Template approval can take time, so submit these in WhatsApp Manager > Message templates now (category **Utility**, language English). They are used from phase 1 and phase 4. Telugu and Tamil versions can follow.

| Name | Body | Sample values |
| --- | --- | --- |
| `signup_approved` | `Hi {{1}}, you're in! Reply to this message to finish setting up Pantry Assistant.` | `Ravi` |
| `pantry_expiry_digest` | `Good morning {{1}}. Your pantry check: {{2}} item(s) expire soon ({{3}}) and {{4}} item(s) have expired ({{5}}). Reply LIST to see everything.` | `Kiran`, `2`, `Milk, Spinach`, `1`, `Yogurt` |

## Project layout

```
app/
  core/              channel-neutral messages and pantry logic (no WhatsApp code here)
  channels/whatsapp/ webhook, signature check, payload parser, sender
  db/                tables and database access
  worker/            background jobs (RQ)
  scheduler/         timed jobs (digests and nudges from phase 4)
  config.py          all settings, read from .env
migrations/          Alembic database migrations, applied on start
tests/
```

Every database change gets a new migration: `docker compose run --rm migrate alembic revision -m "describe the change"`, then edit the generated file.
