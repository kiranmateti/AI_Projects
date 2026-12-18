# Pantry AI Assistant: one backend for WhatsApp and the mobile apps

WhatsApp is the first front end. An Android and iPhone app will follow, and both must use the same
backend services, the same accounts and the same household pantries. This note describes what had to
change in the backend and how it is organised now. The code is in [`../backend`](../backend).

## What was tied to WhatsApp

The prototype worked well as a chat bot, but most of it assumed WhatsApp:

| Area | Before | Why it blocks an app |
| --- | --- | --- |
| Accounts | `users` keyed by `wa_id` (the WhatsApp number) | An app user has no `wa_id`; the same person couldn't use both |
| Business logic | Inside the chat command handler, mixed with reply text | The app needs the same rules with JSON in and out, not chat strings |
| Reply formatting | `*bold*`, emoji and `#3` numbers everywhere | Wrong for a native screen |
| Chat state | "Reply with the date" pending item stored on the user | That is chat-only state, not account state |
| Who added an item | `added_by` stored a `wa_id` | Needs a user, plus which front end it came from |
| Digest | Built and sent straight through the WhatsApp client | App users need push notifications; people on both shouldn't get two alerts |
| AI prompt | "This is WhatsApp" style baked into the system prompt | App replies should use the app's style and point to its buttons |
| Scanning | Only from a WhatsApp media download | The app can scan the barcode live and send just the number, or upload a photo |
| Auth | Only Meta's webhook signature | App users need sign-in and per-user tokens |

## The new shape

```mermaid
flowchart LR
  WAU[WhatsApp user] --> WH["/webhook<br/>WhatsApp adapter"]
  APP[Android / iOS app] --> API["/api/v1<br/>REST + OpenAPI"]
  WH --> CORE
  API --> CORE
  subgraph CORE[Core services: no channel code]
    INV[inventory] --- HH[households]
    SC[scanning] --- AS[assistant]
    US[users] --- DG[digest]
  end
  CORE --> DB[(PostgreSQL)]
  DG --> NR[Notification router]
  NR --> WAN[WhatsApp notifier] --> WAU
  NR --> PN[Push notifier: FCM] --> APP
```

**Core** (`pantry/core`) holds every pantry rule: adding items with shelf-life estimates, used and tossed,
moving between fridge and freezer, expiring lists, monthly waste stats, household invites, barcode and
photo scanning, and the Claude assistant. It takes plain values and returns database objects or small
data classes. It never formats a chat message and never touches HTTP.

**Front ends** are thin adapters on top of core:

- `channels/whatsapp`: webhook security, retry dedupe, batching a burst of photos into one reply, chat
  command parsing and WhatsApp formatting. Nothing about the bot's behaviour changed for users.
- `api`: the REST API for the apps, with sign-in, JSON schemas and an auto-generated OpenAPI spec at
  `/openapi.json` that the Android (Kotlin) and iOS (Swift) clients can be generated from.

Adding another front end later (a web dashboard, Telegram, an Alexa skill) means writing one more
adapter; core stays as it is.

## Accounts and identities

- `users` now has its own numeric `id` and a unique `phone` in E.164 form (`+15551234567`).
- A new `identities` table records how a user is reached on a messaging channel: for WhatsApp the
  `wa_id`, the business number they talk to, `last_inbound_at` (for the 24 hour window) and the chat's
  pending-date state. Other channels can be added as new rows.
- A WhatsApp `wa_id` is the phone number without the `+`, so when someone who already uses WhatsApp signs
  into the app with the same number, they land in the same account and pantry automatically. It works the
  other way too: app first, WhatsApp later.
- `items` records `added_by_user_id` and `added_via` (`whatsapp` or `app`), which also supports the
  planned "Amma added curd" updates.

## App sign-in

- Phone number plus a 6 digit one-time code. The code is sent **on WhatsApp** with an Authentication
  template, so there is no SMS provider to buy and it proves the person owns that WhatsApp number. An SMS
  sender can be added behind the same interface for people without WhatsApp.
- Codes are stored hashed, expire after 5 minutes, allow 5 attempts, and are throttled (one per 30
  seconds, five per hour per number).
- The app gets a short access token (JWT, 30 minutes) and a refresh token (60 days) that rotates on every
  use and can be revoked by logout. Only hashes of refresh tokens are stored.
- Every API call is scoped to the signed-in person's household, so one home never sees another's items.

## Scanning on each front end

| | WhatsApp | App |
| --- | --- | --- |
| Barcode | Photo, decoded on the server | Scanned live on the phone (ML Kit / VisionKit), then `GET /products/{barcode}` |
| No barcode | Photo read by Claude | Same: `POST /scan` with the photo |
| Saving | Added at once, then "reply with the date" | The app shows the candidates, the person confirms, then `POST /items` |

Both paths use the same lookup, the same product cache (names people teach the system on either front end
are remembered for everyone) and the same vision prompt.

## Notifications

The daily digest is now built once and handed to a notification router. Each person has a
`digest_channel` setting:

- `auto` (default): app push if they have the app installed, otherwise WhatsApp. People who use both get
  one alert, not two.
- `whatsapp`, `push` or `both` if they prefer.

WhatsApp delivery keeps the existing rules (free text in the 24 hour window, the approved Utility template
outside it). Push uses a `PushSender` interface; Firebase Cloud Messaging covers both Android and iOS, and
plugs in there once the app has a Firebase project. Until then pushes are logged.

## What did not change

- The WhatsApp webhook URL (`/webhook`), verify token, signature check and every chat command.
- Open Food Facts lookup and caching, barcode decoding, date parsing and shelf-life estimates.
- One deployable service and one database.

## Effect on the version 1 design

The [version 1 design](design-v1.md) plans a Redis queue, a worker and a LangGraph agent. This split fits
it directly: the queue and worker sit between the WhatsApp adapter and core, and the agent's tools (add
item, list expiring, shopping list) call the same core services that the REST API calls, so the agent and
the app can never disagree about the pantry. The data model there should follow the identities change:
`users` keyed by an id with a unique phone, and the `messages` table keyed by channel plus message id.

## Before the app launches

- Plug in an FCM sender in `channels/push.py`.
- Add Alembic migrations (the prototype creates tables on start, which is fine before real data exists).
- Get the `pantry_login_code` Authentication template approved and set a strong `JWT_SECRET`.
- Add per-IP rate limits on `/api/v1/auth/*` at the proxy or with a small middleware.
- Optional: an `Idempotency-Key` header on `POST /items` for app retries on flaky mobile networks.
