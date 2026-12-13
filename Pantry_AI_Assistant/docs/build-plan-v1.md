# Pantry AI Assistant: version 1 build plan

Dec 13, 2026 · Kiran

> Exported from the [Claude Doc](https://claude.ai/artifact/5QHag9kzkMDeetuNmfP4Hi), which is the editable source.

Version 1 is built and tested locally in Docker on the Mac against the WhatsApp test number, in 7 phases, then moved to the cloud in a final phase. It follows the [version 1 design](design-v1.md).

## What you need ready

Local testing needs only two paid top-ups, OpenRouter credits and later Sarvam AI credits; everything else is free until the cloud phase.

| Item | Status | Cost | What to have ready |
| --- | --- | --- | --- |
| WhatsApp test number (Meta app) | You have it | Free for testing | Phone number ID, WhatsApp Business Account ID, app secret, temporary access token, your own phone added as a test recipient |
| OpenRouter account | Needed | Prepaid credits, no subscription; 5.5% fee on card top-ups | An API key and about $10 to $20 of credits for the whole local test phase |
| Sarvam AI account | Needed | ₹100 free credits on signup (about 3 hours of audio); speech-to-text ₹29.40 per hour after that | An API key. Sarvam also offers an embedding model (EmbeddingGemma 2, ₹2 per million tokens), a simple choice for the separate embedding setup |
| Langfuse Cloud | Needed | Free Hobby plan: 50,000 units a month, 30 days of data | Public and secret keys |
| Docker Desktop on the Mac | Install | Free for personal use and small businesses | Runs PostgreSQL with pgvector, Redis, the app and Metabase |
| Tunnel (ngrok or cloudflared) | Install | Free | ngrok's free plan gives one fixed address, so the Meta webhook URL does not change each restart; cloudflared quick tunnels change address each time |
| GitHub repository | Needed | Free private repository | For the code and later deployment |
| Open Food Facts | Nothing to sign up | Free | No key needed |
| WhatsApp message templates | Submit in phase 0 | Approval is free; sending is charged per message | Digest, nudge, low-stock, signup-approved and similar templates, in English first, then Telugu and Tamil |
| Cloud hosting (Railway or Render) | Later, phase 7 | Monthly; check current plans at deploy time | Nothing yet |
| Production WhatsApp number | Later, version 2 | Per-message charges | Nothing yet |

**WhatsApp pricing change to know about:** since 1 October 2026, Meta gives each business phone number 1,000 free service messages a month and charges after that, and utility templates sent inside the 24-hour window are charged again. Testing stays well under that, but at pilot scale every bot reply counts, so the daily message limit and the 2-a-day cap on bot-started messages matter more than before.

Keep all keys in a local .env file on the Mac, never in chat or in the repository.

## Local test setup on the Mac

One docker-compose file starts the whole system on the Mac, and a tunnel connects it to the WhatsApp test number.

| Container | Image or role | Port |
| --- | --- | --- |
| api | FastAPI webhook | 8000 |
| worker | RQ worker: speech-to-text, barcode, LangGraph agent, replies | none |
| scheduler | Hourly and daily jobs (digests, nudges, reports) | none |
| postgres | PostgreSQL with the pgvector extension | 5432 |
| redis | Job queue, counters, de-duplication | 6379 |
| metabase | Admin dashboard, read-only database user | 3000 |

Outside Docker: the ngrok or cloudflared tunnel points at port 8000, and its https address is set as the webhook URL in the Meta app. Langfuse, OpenRouter and Sarvam AI are cloud services called over the internet.

The same Docker image is used later in the cloud, so local and production behave the same.

## Build phases and milestones

Each phase ends with something you can try on your own phone, so problems show up early.

### Phase 0: Setup

- Create the accounts and keys listed above; repository and project skeleton; docker-compose with all containers; .env template.
- Submit the first WhatsApp templates (digest, signup approved), since approval can take time.
- **Milestone:** you send "hi" to the test number and get a reply from the bot running on the Mac.

### Phase 1: Messaging foundation

- Webhook signature check, message de-duplication, Redis queue, worker, reply sender, photo burst batching.
- Database tables for users, households, settings and messages; the app\_settings table with all limits.
- Signup approval flow with Approve and Reject buttons, cooldown and pending cap; short name, country, language and allergy questions; /help with the video link.
- Daily message limit, burst limit, country filter, blocked numbers, basic admin commands.
- **Milestone:** a family member messages the bot, you approve them, they finish signup, and the 11th message of the day is politely refused.

### Phase 2: AI agent, inventory and voice

- Model configuration per role (chat, guard, vision, embeddings, speech-to-text) through settings.
- Topic guard; LangGraph agent with the inventory, leftover, shopping list, settings and clarifying-question tools; replies in the user's language with their short name.
- Sarvam AI voice notes.
- Household sharing: invite link or code, join requests approved by members, 3 phones per household.
- Langfuse tracing on every agent run.
- **Milestone:** in Telugu voice, "add 2 litres of milk to the fridge", "we finished the curd" and "add milk to my shopping list" all work, a second family phone sees the same pantry, and "who won the cricket?" gets the refusal.

### Phase 3: Scanning and allergies

- Barcode decoding, own product catalog, Open Food Facts lookup, label and date reading from photos, shelf-life estimates.
- Allergy checks on every added item, with synonyms and "may contain".
- Receipt scanning with button review and "remove 3, 7" replies.
- **Milestone:** 20 real products from your kitchen and 5 real receipts are added correctly or with one clarifying question, and a peanut product triggers the allergy warning.

### Phase 4: Alerts and daily-use features

- Scheduler jobs: daily digest with one-tap buttons and "needs a date", cook-this-first nudge, freeze-it reminder, low-stock staples, usual items, festival check.
- Partial use, quick restock, "do I have", activity updates, the 2-a-day cap on bot-started messages, template sending outside the 24-hour window.
- **Milestone:** a full week of digests and nudges at the right local times, with button answers updating the stock.

### Phase 5: Knowledge base, recipes and reports for users

- Load the RAG knowledge base: storage and food safety guides (licences checked), recipe collection, curated tips; embeddings through the separate embedding setup.
- Recipe search from expiring items, weekly meal plan, allergy-safe recipes, monthly waste report.
- **Milestone:** "What can I cook tonight?" suggests a regional dish using tomorrow's expiring items and avoids household allergens.

### Phase 6: Admin, feedback and hardening

- Feedback command, occasional prompt and error capture; admin alerts.
- Admin reports: daily\_stats job, WhatsApp admin commands, Metabase dashboard with masked numbers.
- Global AI cost cap, new-account probation, pattern alerts.
- Automated tests for each tool and flow; backup and restore of the database; data deletion when a member leaves.
- **Milestone:** a two-week internal test with you and your family on the Mac with no blocking issues, and admin reports showing real usage and cost.

## Phase 7: Cloud deployment (later)

The Mac setup is for testing only; before sharing with family and friends groups, the bot moves to Railway or Render so it runs when the Mac is off.

- Same Docker image; managed PostgreSQL (with pgvector) and Redis; Metabase as its own service.
- Keys moved into the platform's secret settings; webhook URL switched from the tunnel to the cloud address.
- Permanent system user token in place of the temporary 24-hour token.
- Daily database backups, uptime alerts, and the Langfuse project switched to production.
- **Milestone:** family-and-friends pilot with 5 to 10 households, with admin reports reviewed weekly.

The production WhatsApp number and paid plans follow in version 2.

## Sources

Prices checked on 13 Dec 2026:

- [Sarvam AI API pricing](https://docs.sarvam.ai/api/pricing.md)
- [OpenRouter FAQ (credit fees)](https://openrouter.ai/docs/faq)
- [Pricing on the WhatsApp Business Platform](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing)
- [Langfuse pricing](https://langfuse.com/pricing)
