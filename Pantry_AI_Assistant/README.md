# Pantry AI Assistant

A WhatsApp assistant that helps a household keep track of what is in the pantry, fridge and freezer, warns before food expires, and suggests how to store and cook what is about to go off. The goal is less food waste with as little typing as possible.

> **Status: phase 0 (setup).** The project skeleton runs locally in Docker and answers "hi" on the WhatsApp test number; see [docs/local-setup.md](docs/local-setup.md) to run it. The full version 1 design is in [docs/design-v1.md](docs/design-v1.md), and the phased build plan is in [docs/build-plan-v1.md](docs/build-plan-v1.md).

## What it does

- **Add items the easy way:** by text, WhatsApp voice note, a photo of the product (barcode and printed date), or a photo of a grocery receipt.
- **Barcode scanning:** WhatsApp can't scan live, so the member sends a photo. The backend decodes the EAN/UPC barcode, looks the product up in its own catalog and then Open Food Facts, and reads the printed "Best before / Use by" date with a vision model. GS1 DataMatrix and Digital Link QR codes can carry the expiry date directly, in which case the photo reading step is skipped. With no readable date, a conservative shelf-life estimate is used and labelled as an estimate.
- **Expiry alerts:** a daily digest of near-expiry and expired items at each member's chosen local time, plus "what's expired?" on demand.
- **Tips and recipes:** storage, cooking and food safety tips from a curated knowledge base, and recipes built from what is in stock and about to expire.
- **Leftovers and shopping list:** tracks cooked meals as well as groceries, and keeps a shared shopping list.
- **Households:** one phone number is one account, and family members can share a household pantry.
- **Languages:** English, Telugu, Tamil and other South Indian languages, in text or voice.
- **Safety:** allergy warnings, guardrails that keep the assistant on pantry and kitchen topics, usage limits and signup approval for the family-and-friends launch.

## Planned architecture

The webhook only checks and queues each message; a worker does the slow work (speech-to-text, barcode decoding, product lookup, the agent), so the design can scale past one server.

| Area | Choice |
| --- | --- |
| Language | Python 3.12 |
| Webhook API | FastAPI (Meta signature check, retry dedupe, immediate 200) |
| Queue | Redis with RQ |
| Agent | LangGraph, with LangChain tools and prompts |
| AI models | OpenRouter (Claude by default, cheaper models per task) |
| Speech-to-text | Sarvam AI |
| Barcodes | zxing-cpp |
| Product data | Own catalog, then Open Food Facts |
| Database | PostgreSQL (also the LangGraph checkpointer) |
| Knowledge base | RAG over curated storage, food safety and recipe content |
| Monitoring | Langfuse and app logs |
| Hosting | Docker on Railway or Render with managed PostgreSQL and Redis |

See the design doc for the data model, conversation model, usage limits, admin reports and the version 2 roadmap.

## Folder layout

- `README.md`: this overview
- `app/`, `migrations/`, `tests/`: application code, database migrations and tests
- `docker-compose.yml`, `Dockerfile`, `.env.example`: local setup (copy `.env.example` to `.env`)
- `docs/local-setup.md`: how to run it on the Mac and connect the WhatsApp test number
- `docs/design-v1.md`: version 1 design, exported from the editable [Claude Doc](https://claude.ai/artifact/VNyDVvSL4NasBq9hQ3T45h)
- `docs/build-plan-v1.md`: version 1 build plan (accounts to set up, local Docker setup, 7 build phases and the cloud move), exported from its [Claude Doc](https://claude.ai/artifact/5QHag9kzkMDeetuNmfP4Hi)

## Next steps

Development follows the [build plan](docs/build-plan-v1.md): it runs locally in Docker on a Mac against the WhatsApp Business test number, phase by phase, then moves to Railway or Render. Production WhatsApp setup (permanent token, production numbers, approved templates) comes later.
