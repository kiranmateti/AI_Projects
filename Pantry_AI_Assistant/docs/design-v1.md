# Pantry AI Assistant: version 1 design

Dec 13, 2026 · Kiran

> Exported from the [Claude Doc](https://claude.ai/artifact/VNyDVvSL4NasBq9hQ3T45h), which is the editable source.

## Overview

Pantry AI Assistant is a WhatsApp bot that tracks a household's pantry, fridge and freezer, warns before food expires, and helps cook what is about to go off. Version 1 is for family and friends; a public launch with paid subscriptions follows if usage and feedback are good.

Version 1 scope:

- Talk naturally in text or WhatsApp voice notes, in English, Telugu, Tamil and other South Indian languages.
- Add items by text, voice, product photo (barcode and printed date), or grocery receipt photo.
- Track leftovers (cooked meals) as well as groceries.
- Daily digest of near-expiry and expired items, plus "what's expired?" on demand.
- Cooking, storage and food safety tips, and recipes built from what is in stock.
- A shared shopping list.

Development starts on the existing WhatsApp Business test account and test number; production WhatsApp setup comes later.

## Accounts, households and language

One WhatsApp phone number is one account, and signup asks only for a short name, country, preferred language and food allergies.

- **Signup:** on the first message the bot asks for a short name, country and preferred language (English, Telugu, Tamil, Kannada, Malayalam, Hindi to start). It also asks about food allergies (see Allergy warnings); "none" is a fine answer. It asks no diet questions.
- **Any language in, chosen language out:** the user can type or speak in any language, including mixes like Telugu with English words. Replies always come back in the chosen language, which the user can change any time ("reply in Tamil").
- **Country** sets the time zone, date order (12/20 vs 20/12), units and which digest template is used.
- **Household sharing:** a user can invite family members, who then share one pantry, fridge, freezer and shopping list. Each member keeps their own language and digest time. Every item and list entry records who added it. There is one database for everyone: each household has an ID, each phone number belongs to one household, and every item and list row carries that household ID, so members see the same data and other homes never see it. A household can have at most 3 phone numbers (setting max\_phones\_per\_household); children without a phone added for allergies do not count. Family members join without the admin's approval, in one of two ways. Invite: a member sends "invite family" and gets a WhatsApp link (wa.me link with the join code filled in) or a short code to share; it works once and expires after 24 hours. Request: a new number sends "join" with an existing member's name and number, and any existing member approves or rejects it with a button. Members can leave, and the owner can remove a member, which ends their access at once.
- **Short name:** the first signup question is "What should I call you?", suggesting the WhatsApp profile name as a one-tap default. The short name (e.g. Kiran, Amma, Arjun) is used when the bot replies, in greetings, in "Amma added curd" updates and who-added labels, and in allergy warnings. In replies the bot addresses the user by name naturally, as a person would: at the start of a conversation, in digests and nudges ("Good morning Kiran, 2 items expire today"), and in warnings, but not in every quick reply in a back-and-forth. It can be changed any time ("call me Kiran").

## Conversation model

Every message is understood by an AI agent built with LangGraph that calls tools, instead of a fixed command parser. The language models run through OpenRouter, with Claude as the default model.

1. The incoming message is turned into text plus images: text as is, voice notes through speech-to-text, photos passed as images.
2. Claude receives that, the user's language and recent conversation, and a short summary of the household's stock.
3. Claude decides what the user meant and calls one or more tools.
4. The reply is written in the user's chosen language.

Agent tools:

| Group | Tool | What it does | Example request |
| --- | --- | --- | --- |
| Inventory | add\_items | Adds one or more items with all details | "Add 2 litres of milk to the fridge" |
| Inventory | update\_item | Changes quantity, location or expiry | "Move the paneer to the freezer" |
| Inventory | use\_or\_remove\_item | Marks an item used or thrown away | "We finished the curd" |
| Inventory | list\_items | Lists stock by location | "What's in the fridge?" |
| Inventory | list\_expiring | Lists items expiring soon or already expired | "What's expired?" |
| Shopping list | add\_to\_shopping\_list, remove\_from\_shopping\_list, show\_shopping\_list, tick\_off\_shopping\_item | Manages the shared list | "Add milk to my shopping list" |
| Scanning | decode\_barcode | Reads the GTIN (and GS1 date if present) from a photo | Product photo |
| Scanning | lookup\_product | Own catalog, then Open Food Facts | Product photo |
| Scanning | read\_label | Reads product name, size and printed date from a photo | Photo with no barcode |
| Scanning | parse\_receipt | Turns a receipt photo into a list of items for review | Receipt photo |
| Leftovers | estimate\_shelf\_life | Suggests an expiry from food type, location and cooked date | "Add leftover sambar" |
| Knowledge | search\_knowledge, search\_recipes | RAG search over tips, storage guidance and recipes | "What can I cook tonight?" |
| Knowledge | web\_search (optional) | Fallback only when the knowledge base has nothing useful, limited to trusted sites | An unusual product or dish |
| Conversation | ask\_user | Asks one clarifying question, with buttons where possible | "Fridge or freezer?" |
| Settings | update\_settings, invite\_member | Language, digest time, household invites | "Send my digest at 8 am" |

A full web browser is not needed. Tips and recipes come from the RAG knowledge base, which is faster, cheaper and gives consistent, checked answers. A web search API (for example Tavily or Brave Search, both with LangChain integrations) is an optional fallback, switched off by default in version 1.

Short commands such as `list` still work as a fast path without calling Claude.

**Voice notes:** WhatsApp sends voice notes as audio files, and Claude does not take audio directly, so a speech-to-text step runs first. Sarvam AI, built for Indian languages, is the starting provider; it can be swapped through settings if testing shows poor results.

**Scope:** the assistant answers only pantry, storage, food safety and cooking topics, and politely declines anything else.

## Item details

The assistant fills in every item's details itself and asks only for what it cannot work out.

| Field | Values | How it is filled |
| --- | --- | --- |
| Name | Free text | From the message, barcode lookup, label or receipt |
| Kind | Packaged, fresh, leftover | Inferred from the product |
| Form | Solid, liquid, counted | Inferred (milk is liquid, eggs are counted) |
| Quantity and unit | g, kg, ml, L, pieces | From the message or package; asked if missing and it matters |
| Location | Pantry, fridge, freezer | Inferred (milk goes to the fridge, rice to the pantry); asked when it could be either |
| Expiry date | A date | Printed date, user's date, or an estimate |
| Expiry source | Printed, user, estimated | Estimated dates show "est." |
| Added by, added on | Household member, date | Automatic |

Example question when unclear: "Is the paneer in the fridge or the freezer?"

**Leftovers:** "Add leftover sambar" creates a leftover item. The bot asks when it was cooked and where it is stored, suggests a safe expiry (usually 3 to 4 days in the fridge, longer in the freezer), and lets the user change it. If it is unclear whether something is a grocery or a cooked dish, the bot asks.

## Allergy warnings

Each member's food allergies are collected at signup, and every item added to the household is checked against all members' allergies, with a warning at the moment it is added.

**At signup:** "Does anyone in your family have food allergies? For example peanuts, tree nuts, milk, egg, wheat or gluten, sesame, soy, fish, shellfish, mustard, or anything else like avocado or a specific oil. Reply 'none' to skip." The answer can be free text or a voice note in any language. Allergies can be changed any time ("add allergy sesame", "my son is allergic to cashews").

**Per member, checked for the whole household.** Allergies belong to a person, but the pantry is shared, so each item is checked against everyone in the household. Family members without their own phone (such as children) can be added by name. Warnings name the person: "Careful: this mixture contains peanuts. Arjun is allergic to peanuts."

**Where ingredients come from:**

| Source | What it gives |
| --- | --- |
| Open Food Facts | Ingredients, allergens and "may contain" traces for many packaged products |
| Own product catalog | Ingredients and allergens saved from earlier scans and corrections |
| Label photo | The model reads the ingredients list and the "Contains" line from the package |
| Receipt line | Product name only, so it is matched to the catalog; otherwise marked unknown |
| Fresh items and leftovers | Inferred from the name (peanut chutney contains peanuts); for leftovers the bot asks only when a common dish usually includes an allergen |

**Matching:** allergens are matched with a synonyms table covering regional and ingredient names, e.g. groundnut and palli for peanut, kaju for cashew, whey and casein for milk, maida and atta for wheat. The model double-checks unclear ingredient lists.

**What the user sees:**

- **Contains an allergen:** a clear warning when the item is added. The item is still saved, but it is flagged, and lists and digests show a warning mark next to it.
- **May contain (traces):** a softer note: "May contain traces of tree nuts."
- **Ingredients unknown:** "I couldn't check the ingredients for this. Send a photo of the ingredients list to check for allergens." The item is marked "allergens not checked".
- **Receipt scans:** the review list shows all allergy warnings together.
- **Recipes and meal plans** never suggest dishes containing a household member's allergen, and say so ("peanut-free").

**Disclaimer:** allergy warnings are best-effort and may miss things. Users are told once at signup, and briefly in each warning, to always read the package label. The bot gives no medical advice.

**Privacy:** allergy data is health information. It is stored only for warnings, never sent to models beyond what a check needs, and deleted when a member leaves or asks.

**New tools:** update\_allergies (add or remove a person's allergies) and check\_allergens (runs inside add\_items, receipt parsing and recipe search).

**Data:**

| Table | Key fields | Purpose |
| --- | --- | --- |
| household\_people | id, household\_id, name, user\_id (empty for children without a phone) | Everyone whose allergies are tracked |
| allergies | person\_id, allergen, note | Each person's allergies |
| allergen\_synonyms | allergen, term, language | Regional and ingredient names for matching |
| products (new fields) | ingredients, allergens, traces | Ingredient data in the own catalog |
| items (new fields) | allergens, allergen\_status (checked, contains, may contain, not checked) | Flags shown in lists and digests |

## Barcode and product photo scanning

WhatsApp cannot scan barcodes live, so the user sends a photo and the item is saved automatically when everything is read with confidence.

1. **Photo arrives.** The webhook gets an image message, and the worker downloads it from the WhatsApp media API.
2. **Decode the barcode** (zxing-cpp) to get the GTIN number. GS1 DataMatrix and GS1 Digital Link QR codes can also carry the expiry date and batch; when present, the date comes straight from the code.
3. **Look up the product** in this order: our own product catalog, then Open Food Facts, then optionally a paid database (UPCitemdb or Go-UPC) later.
4. **Read the printed date.** A normal retail barcode holds only the product ID, so Claude reads the "Best before / Use by / Exp" text from the photo and returns a structured date.
5. **Fill the gaps.** Claude infers kind, form, quantity, unit and location. With no printed date, the shelf-life estimate is used and marked "est.".
6. **Save or ask.** High confidence: save at once and reply "Added Amul butter 500 g, fridge, expires 20 Jan" with an Undo button. Low confidence: ask one question first.

**No barcode or unknown product:** Claude identifies the product, brand and size straight from the label, which also covers loose fruit and vegetables.

**Own product catalog:** Open Food Facts coverage of Indian products is weak. Each time a user confirms or corrects a scanned product, it is saved against its barcode, so the next scan of that product by anyone is instant. Over time this becomes the project's own catalog for India.

**Batching:** several photos sent in a burst get one combined reply, which keeps WhatsApp costs and chat noise down.

## Grocery receipt scanning

A receipt photo becomes a reviewed list of items, sorted into pantry, fridge and freezer, that the user adds in one step.

1. The user sends one or more photos of the receipt.
2. Claude reads every line and expands short store names, e.g. "AMUL TAZA TM 1L" becomes Amul Taaza toned milk, 1 L. It also reads the purchase date.
3. Each line is sorted into pantry, fridge or freezer. Non-food lines (soap, detergent, carry bags) are skipped.
4. Receipts carry no expiry dates, so each item gets an estimated expiry counted from the purchase date, marked "est.". Scanning the package later replaces it with the printed date.
5. The bot shows the list for review, grouped by location: "Found 14 items: Fridge (5) milk, curd, paneer... Pantry (8)... Freezer (1). Skipped 3 non-food items."
6. The user confirms, and the items are saved. Items that were on the shopping list are ticked off.

**Review screen:** in version 1 the bot shows the list with Add all, Review and Cancel buttons, and the user can reply "remove 3, 7" or "move 5 to freezer" by text or voice. A WhatsApp Flow form (an in-chat checklist where the user ticks items and changes locations) is planned for version 2.

## Alerts and digest

Each member gets a daily digest by default at a time they choose; weekly is an option to add later if people want it.

- The digest lists items expiring in the next few days and items already expired, in the member's language.
- "What's expired?" or "what expires this week?" works any time.
- Each digest ends with a quick action, e.g. "Reply USED or TOSSED for each", so the stock stays accurate and waste stats can be counted.
- WhatsApp allows free-form messages only within 24 hours of the user's last message. Outside that window the digest goes out as an approved Utility template, so a template is needed for each language (English, Telugu, Tamil and so on).
- Utility template messages are charged per message by Meta, so the digest is skipped on days with nothing expiring.
- **Needs a date:** the digest also lists items with no expiry date or only an estimate (up to 5 a day, oldest first), e.g. "These have no date: rice, ghee, pickle. Reply like 'rice 12/2027' or tap Skip". Answers update the item and mark the date as user-given.

## Recipes, tips and shopping list

Recipes use what the household actually has, starting with what expires first.

- **Recipes:** "What can I cook with my leftovers?" sends Claude the current pantry, fridge and freezer stock sorted by expiry. It suggests dishes that use soon-to-expire items and leftovers first, and says which items each dish uses.
- **Tips:** storage, food safety and cooking questions are answered in the user's language, e.g. "How long does cooked rice last in the fridge?"
- **Shopping list:** one shared list per household. "Add milk to my shopping list" adds it, "show my shopping list" shows every entry with who added it. When an item is used up or thrown out, the bot offers to add it to the list, and items bought on a scanned receipt are ticked off.

## Daily-use features

Version 1 also includes features that cut typing, cut waste and make shopping easier, so the bot is worth opening every day.

| Area | Feature | How it works |
| --- | --- | --- |
| Less typing | One-tap digest buttons | Each digest item has Used, Threw away and Still have buttons (a WhatsApp list message when there are more than 3 items) |
| Less typing | Quick restock | "Bought the usual" re-adds the household's regular items, learned from what they buy most often, after a quick review |
| Less typing | Partial use by voice | "Used half the milk" or "used 1 kg rice" reduces the quantity instead of removing the item |
| Less waste | "Cook this first" nudge | Around 5 PM local time, if items expire tomorrow: "Spinach and paneer expire tomorrow. Want a palak paneer recipe?" |
| Less waste | Freeze-it reminder | For freezable items (bread, meat, cooked dal) 2 days before expiry: "Bread expires in 2 days. Freeze it?" with a Move to freezer button |
| Less waste | Monthly waste report | On the 1st: items used versus thrown away, and estimated money saved, e.g. "You saved ₹1,200 and wasted 3 items" |
| Smarter shopping | Low-stock staples alert | Rice, dal, oil, atta and other staples are tracked by usage rate; when stock runs low, "Atta is running low. Add to list?" |
| Smarter shopping | Store-aisle order | The shopping list is grouped by section (vegetables, dairy, grains, spices, household) |
| Smarter shopping | "Do I have…?" | Quick yes or no with quantity and expiry, for use in the store |
| Family | Household activity updates | Members see short updates like "Amma added curd"; each member can mute them |
| Indian kitchens | Regional recipes, festivals and fasting | Recipes match the user's region and language; around festivals and fasting days (Ekadashi, Navratri, Ramadan) suggestions follow those foods |
| Indian kitchens | Bulk staples | A 25 kg rice bag or 5 L oil tin is tracked by estimated daily use, so the bot predicts when it will run out |
| Indian kitchens | Weekly meal plan | "Plan my meals for the week" builds a plan from current stock, expiring items first, and adds missing ingredients to the shopping list |

**Bot-started messages.** Nudges, freeze reminders, low-stock alerts and reports are sent by the bot, so they do not count toward the user's daily limit. Outside WhatsApp's 24-hour window, each needs an approved template in every language. Meta may classify recipe suggestions as Marketing rather than Utility templates, which cost more, so template wording needs care. To avoid annoying people, max\_proactive\_messages\_per\_day (default 2, digest included) caps them, and each type can be switched off by the user ("stop nudges").

**New agent tools:**

| Tool | What it does |
| --- | --- |
| use\_partial | Reduces an item's quantity ("half the milk", "1 kg rice") |
| restock\_usual | Shows the household's usual items and adds the confirmed ones |
| check\_have | Answers "Do I have…?" with quantity and expiry |
| plan\_meals | Builds a weekly meal plan from stock and adds missing items to the list |
| set\_preferences | Turns nudges, activity updates and reports on or off |

**New and changed tables:**

| Table | Key fields | Purpose |
| --- | --- | --- |
| items (new fields) | is\_staple, is\_bulk, daily\_use\_rate, low\_stock\_threshold, price | Staples, bulk tracking, savings estimates |
| usual\_items | household\_id, name, typical\_quantity, unit, times\_bought | Learned "the usual" list |
| shopping\_list\_items (new field) | aisle\_section | Store-aisle grouping |
| meal\_plans | household\_id, week\_start, days (JSON) | Saved weekly plans |
| notifications | user\_id, type, item\_ids, sent\_at, response | Caps bot-started messages and records button answers |
| user\_preferences | user\_id, nudges\_on, activity\_updates\_on, reports\_on, region | Per-member switches |
| festival\_calendar | date, name, region, food\_tags | Festival and fasting suggestions |
| product price data | price on receipt lines and items | Money-saved estimates come from receipt prices, or average prices when unknown |

**Scheduler jobs:**

| Job | When | What it does |
| --- | --- | --- |
| Daily digest | Each member's chosen time | Expiring and expired items with one-tap buttons |
| Cook-this-first nudge | Around 5 PM local | Recipe idea for items expiring tomorrow |
| Freeze-it reminder | Daily, with the digest or nudge | Freezable items 2 days from expiry |
| Low-stock check | Daily | Staples and bulk items below threshold, with Add to list |
| Usual-items learner | Weekly | Updates usual\_items from purchase history |
| Monthly waste report | 1st of the month | Used versus wasted, money saved |
| Festival check | Daily | Adds festival or fasting suggestions a few days ahead |

## Feedback

Users can report problems any time with /feedback, and the bot occasionally asks how it is going, so issues reach the developers quickly.

- **Any time:** "/feedback the receipt missed two items" (or just "feedback", in any language) saves the message and replies "Thanks, the team will look at it." A photo or voice note can be attached.
- **Occasional prompt:** after every 15 messages a user sends, or at the end of an active day, the bot asks "How is Pantry Assistant working for you?" with Good, Has problems and Skip buttons. "Has problems" asks for one line of detail. A user is asked at most once a week.
- **When something breaks:** if a request fails, the bot says "Something went wrong, sorry. Reply /feedback to tell us what you were doing" and the error is logged automatically.
- **Context for developers:** each feedback entry stores the user's last few messages and the agent trace ID from Langfuse or LangSmith, so the problem can be reproduced.
- **Alerts:** new feedback is sent to the admin WhatsApp number at once; "admin feedback" lists recent entries.
- Feedback messages and prompts do not count toward the daily limit.

| Setting | Default | Meaning |
| --- | --- | --- |
| feedback\_prompt\_after\_messages | 15 | Messages before the prompt is shown |
| feedback\_prompt\_min\_days | 7 | Minimum days between prompts for one user |
| feedback\_end\_of\_day\_prompt | on | Also ask at the end of an active day |

| Table | Key fields | Purpose |
| --- | --- | --- |
| feedback | id, user\_id, household\_id, type (command, prompt, error), rating, text, media\_id, recent\_message\_ids, trace\_id, status (new, seen, fixed), created\_at | Everything users report, with context to reproduce it |

## Help and how-to video

/help replies with a short how-to video on YouTube Shorts plus a few example messages, and the same video is in the welcome message after signup.

- **/help** (or "help", or the same word in the user's language) sends the video link for the user's language, with 4 or 5 example messages to try, e.g. "Send a photo of a barcode", "Add leftover sambar", "What can I cook tonight?"
- **Welcome message:** after a user picks their language at signup, the bot sends the same video and examples.
- **Link preview:** the link is sent with WhatsApp's link preview on, so the video thumbnail shows in the chat.
- **One place to change it:** the links live in the app\_settings table, one per language, with English as the fallback when a language has no video yet. A new video goes live by changing the link, with no redeploy.
- /help never counts toward the daily limit and works even when the limit is reached.

| Setting | Example value | Meaning |
| --- | --- | --- |
| help\_video\_url\_en | https://youtube.com/shorts/… | English how-to video |
| help\_video\_url\_te | https://youtube.com/shorts/… | Telugu how-to video, falls back to English if empty |
| help\_video\_url\_ta | https://youtube.com/shorts/… | Tamil how-to video, falls back to English if empty |

## System architecture

The webhook only checks and queues each message; a worker does the slow work, so the design scales past one server, unlike the prototype.

```mermaid
flowchart LR
  WA[WhatsApp member] -->|message, photo, voice| WH[Webhook API\nFastAPI]
  WH -->|signature + dedupe, 200 OK| Q[(Redis queue)]
  Q --> W[Worker]
  W --> STT[Speech-to-text\nSarvam AI]
  W --> BC[Barcode decode\nzxing-cpp]
  W --> PL[Product lookup\ncatalog, Open Food Facts]
  W --> AG[LangGraph agent]
  AG -->|model calls| OR[OpenRouter]
  AG -->|SQL| DB[(PostgreSQL)]
  AG -->|tips, recipes| KB[(RAG knowledge base)]
  SCH[Hourly scheduler] -->|daily digests| W
  W -->|replies| API[WhatsApp Cloud API] --> WA
```

A member's message goes from WhatsApp to the webhook, into the queue, and to a worker. The worker turns voice into text, decodes barcodes, looks up products, and runs the LangGraph agent, which calls a model through OpenRouter and decides which tools to call. The agent reads household data with exact SQL queries and looks up tips and recipes in the RAG knowledge base. Replies and daily digests go back out through the WhatsApp API.

### Components and technology

| Component | Technology | Role |
| --- | --- | --- |
| Language | Python 3.12 | All services in one codebase |
| Webhook API | FastAPI | Checks Meta's signature, records the message ID so retries are handled once, answers 200 at once |
| Job queue | Redis with RQ | Survives restarts, allows several workers, groups a burst of photos into one reply |
| Agent | LangGraph | The conversation as a graph: understand, ask a question if unclear, call tools, reply. Keeps state across turns, so a follow-up answer like "freezer" continues the right task |
| Tools and prompts | LangChain | Tool definitions (add item, list expiring, shopping list and so on), prompt templates, structured output for items, dates and receipts |
| AI models | OpenRouter | One API key and one API for many models. Claude by default for reasoning, photo and receipt reading; a cheaper model can be set per task (simple messages, translations) without code changes |
| Speech-to-text | Sarvam AI | Sarvam AI to start; Google Speech-to-Text or an audio model through OpenRouter if testing shows poor results |
| Barcode decoding | zxing-cpp | Reads EAN/UPC barcodes and GS1 DataMatrix and QR codes from photos |
| Product data | Own catalog, then Open Food Facts | Paid database (UPCitemdb or Go-UPC) only if coverage is poor |
| Database | PostgreSQL | All household, item, list and catalog data (see Data model) |
| Agent memory | LangGraph Postgres checkpointer | Saves each conversation's state in the same database |
| Photo storage | S3-compatible object storage | Photos kept briefly for retries and debugging, then deleted |
| Scheduler | Hourly job (APScheduler or the queue's scheduler) | Sends each member's digest at their chosen local time |
| Monitoring | Langfuse, plus app logs | Traces each agent run to debug wrong answers and track model cost |
| Hosting | Docker on Railway or Render, with managed PostgreSQL and Redis | One image for webhook and worker |

## Data model

All data lives in one PostgreSQL database: the data is relational (households share items and lists), it handles JSON for raw AI output, and the pgvector extension can add fuzzy product matching later.

| Table | Key fields | Purpose |
| --- | --- | --- |
| households | id, name, invite\_code, created\_at | A shared pantry for a family |
| users | id, phone (unique), household\_id, display\_name, country, language, time\_zone, date\_format, digest\_time, digest\_frequency, last\_message\_at | One row per WhatsApp number; last\_message\_at decides free-form reply or template |
| items | id, household\_id, product\_gtin, name, kind (packaged, fresh, leftover), form (solid, liquid, counted), quantity, unit, location (pantry, fridge, freezer), expiry\_date, expiry\_source (printed, user, estimated), cooked\_on, status (active, used, tossed), added\_by, added\_via (text, voice, barcode, photo, receipt), receipt\_id, created\_at | Everything in stock, including leftovers |
| item\_events | id, item\_id, user\_id, event (added, updated, moved, used, tossed), created\_at | History for undo and waste stats |
| products | gtin (primary key), name, brand, size, category, default\_location, shelf\_life\_days, source (user, Open Food Facts, paid), confirmations, updated\_at | The project's own product catalog, filled from confirmed scans |
| shelf\_life\_rules | category, location, days | Expiry estimates when no date is printed |
| receipts | id, household\_id, uploaded\_by, store, purchase\_date, status (pending review, added, cancelled), extracted\_lines (JSON) | Receipt scans waiting for or past review |
| shopping\_list\_items | id, household\_id, name, quantity, added\_by, status (open, bought), created\_at, bought\_at | The shared shopping list |
| messages | wa\_message\_id (unique), user\_id, type (text, audio, image, button), received\_at, processed\_at | Stops duplicate handling of Meta retries; audit trail |
| LangGraph checkpoints | thread per user | Conversation state, managed by LangGraph |
| subscriptions (later) | household\_id, plan, status, period\_end | Paid plans for the public launch |

## Knowledge base (RAG)

The RAG knowledge base lives in the same PostgreSQL database using the pgvector extension, so there is one database to run, back up and secure.

RAG is used only where the answer comes from reference knowledge. The household's own data is always read with exact SQL queries, because a similarity search could return the wrong item or a stale date.

| Question or task | How it is answered |
| --- | --- |
| What's in my fridge, what's expiring, my shopping list, daily digest | SQL on items and shopping\_list\_items (no RAG) |
| How do I store coriander, is this safe to eat, how long does cooked rice last | RAG over storage and food safety guides |
| What can I cook tonight | SQL for expiring items and leftovers, then RAG over the recipe collection for dishes using them, then the model writes the answer |
| Estimated expiry when no date is printed | shelf\_life\_rules table first, RAG over shelf-life guides for anything not covered |
| Receipt line "TAZA TM 1L" or a spoken "thayir" to a known product | Vector match against product names in the own catalog |

**What goes in the knowledge base:**

- Storage and shelf-life guides for pantry, fridge and freezer, including Indian staples (dals, atta, ghee, pickles, paneer).
- Food safety guidance, e.g. from FSSAI (India) and USDA FoodKeeper (US). Check each source's licence before loading it.
- A recipe collection tagged with ingredients, cuisine and region (Andhra, Tamil, Kerala, Karnataka, North Indian, Western).
- Our own curated tips written for the bot.

**How it works:**

1. **Load:** documents are split into short chunks, embedded with a multilingual embedding model, and stored with tags (topic, food category, location, cuisine).
2. **Ask:** the LangGraph agent calls a search\_knowledge or search\_recipes tool, built with LangChain's PGVector integration. The query is rewritten in English first, so a Telugu or Tamil question finds English content.
3. **Answer:** the top matches go to the model through OpenRouter, which answers in the user's language and only from the retrieved content plus the household's stock.

**Tables added:**

| Table | Key fields | Purpose |
| --- | --- | --- |
| kb\_documents | id, source, title, url, language, licence, loaded\_at | Where each piece of knowledge came from |
| kb\_chunks | id, document\_id, content, embedding (vector), tags (JSON) | Searchable chunks of guides and tips |
| recipes | id, title, cuisine, region, ingredients, steps, diet\_tags, embedding (vector) | Recipe search by ingredients and similarity |
| products.name\_embedding | vector column on the existing products table | Fuzzy matching of receipt lines and spoken names |

**Model configuration.** Each AI role has its own configuration, so a provider or model can be switched by changing settings, with no code change:

| Role | Settings | Default |
| --- | --- | --- |
| Chat and agent | CHAT\_PROVIDER, CHAT\_BASE\_URL, CHAT\_API\_KEY, CHAT\_MODEL | OpenRouter, a Claude model |
| Topic guard | GUARD\_PROVIDER, GUARD\_BASE\_URL, GUARD\_API\_KEY, GUARD\_MODEL | OpenRouter, a small cheap model |
| Vision (photos, receipts) | VISION\_PROVIDER, VISION\_BASE\_URL, VISION\_API\_KEY, VISION\_MODEL | OpenRouter, a Claude model |
| Embeddings | EMBED\_PROVIDER, EMBED\_BASE\_URL, EMBED\_API\_KEY, EMBED\_MODEL, EMBED\_DIMENSIONS | Separate setup: OpenRouter or any OpenAI-compatible embeddings provider |
| Speech-to-text | STT\_PROVIDER, STT\_API\_KEY, STT\_MODEL | Sarvam AI |

API keys live in the hosting platform's secret settings, never in the database or code.

**Changing the embedding model:** stored vectors only work with the model that made them. Switching models means re-embedding all knowledge base chunks, recipes and product names with a one-off re-index job, and the vector column's size must match the new model's dimensions (EMBED\_DIMENSIONS). Each stored vector records the model name, so a mismatch is caught instead of returning bad matches.

## Guardrails

The assistant only helps with pantry, fridge and freezer management, cooking, recipes, food storage and food safety; anything else gets a short, polite refusal in the user's language.

**Topic guard (first step of every message).** A guard node runs at the start of the LangGraph flow, before the main agent. A small, cheap model through OpenRouter labels each message:

| Label | Examples | What happens |
| --- | --- | --- |
| In scope | "Add milk", "what can I cook?", "how to store coriander?" | Goes to the main agent |
| Greeting or thanks | "Hi", "thank you" | Short friendly reply with a hint of what the bot can do |
| Out of scope | Cricket scores, homework, coding, politics, general chat | Fixed refusal, main agent is never called |
| Needs care | Allergies, medical diets, "is this safe for my baby?" | General food safety guidance only, plus "please check with a doctor" |
| Unsafe or abusive | Harmful requests, abuse, attempts to change the bot's rules | Fixed refusal; repeated attempts trigger a cooldown |

**Refusal message.** A fixed, pre-written text, translated once for each supported language, not generated each time. English version: "Sorry, I can only help with your pantry, groceries, cooking and food storage. Try asking 'What's expiring this week?' or 'What can I cook tonight?'"

**Other layers:**

- **System prompt:** the main agent is told its scope again, and to answer only from tool results, the knowledge base and the household's stock.
- **Tools limit actions:** the model can only act through the listed tools. The household ID is added by the code from the sender's phone number, never taken from the model, so one household can never see or change another's data.
- **Photos and receipts are data:** text read from a photo or receipt is never treated as an instruction, which blocks prompt injection hidden in images.
- **Output check:** before sending, the reply is checked for the user's chosen language and length (fits WhatsApp), and food safety advice errs on the safe side ("when in doubt, throw it out").
- **Usage limits:** the daily message limit per user (see Usage limits below), plus caps on voice note length (for example 2 minutes), photo size and photos per burst; a monthly AI cost cap per household with an alert. These limits become the free-tier rules for paid plans later.
- **Privacy:** only what the task needs is sent to the model; photos and voice notes are deleted after processing.
- **Monitoring:** every refusal and guard label is logged in Langfuse or LangSmith, and reviewed weekly to fix wrong refusals.

## Usage limits

Each user can send 10 messages a day by default, and that number is changed in one place without redeploying the app.

**One place to change it.** An app\_settings table in PostgreSQL holds the limits. Changing daily\_message\_limit from 10 to 20 or 50 takes effect within a minute for every user (the worker caches settings for 60 seconds).

| Setting | Default | Meaning |
| --- | --- | --- |
| daily\_message\_limit | 10 | Messages each user can send per day |
| limit\_warning\_at | 8 | When to add "2 messages left today" to the reply |
| max\_voice\_seconds | 120 | Longest voice note accepted |
| max\_photos\_per\_burst | 5 | Photos handled from one burst |
| monthly\_ai\_cost\_alert | Set by you | Alerts you when total AI spend passes this amount |

A per-user override column on users (empty by default) lets you give yourself or a tester a higher limit. When paid plans arrive, each plan gets its own limit in a plans table, with the same lookup order: user override, then plan, then the app default.

**What counts as one message:**

- Each text or voice message the bot answers counts as one.
- A burst of photos (or a multi-page receipt) sent together gets one combined reply and counts as one.
- Daily digests, "Undo" and button taps on a bot question do not count, so a user is never cut off mid-task.
- Off-topic messages do not count. They get only the fixed refusal from the topic guard, with no main agent call. To stop spam, after 5 off-topic messages in a row (setting off\_topic\_cooldown\_after) the bot stays silent for an hour.

**When the limit is reached:** the bot sends one message in the user's language, e.g. "You've used your 10 messages for today. I'll be ready again at midnight." Further messages that day get no reply and no AI call, so they cost nothing. The count resets at midnight in the user's own time zone.

**How it is counted:** a Redis counter per user per day (atomic, expires after the day) checked in the webhook worker before any AI or speech-to-text call. Each day's totals are also saved to a usage\_daily table in PostgreSQL for cost reports and for choosing the right limits for paid plans.

| Table | Key fields | Purpose |
| --- | --- | --- |
| app\_settings | key, value, updated\_at, updated\_by | Global limits and switches, one place to change them |
| usage\_daily | user\_id, date, messages, ai\_tokens, ai\_cost, stt\_seconds | Daily usage and cost per user |
| users.message\_limit\_override | number, empty by default | Higher or lower limit for one user |

## Bot and abuse protection

If the number is shared publicly, signups are gated and every layer that costs money has a hard cap, so a flood of fake accounts cannot run up the bill.

WhatsApp numbers must be verified by WhatsApp, which makes fake accounts harder but not impossible (virtual numbers exist). These layers apply in order, and each is cheap and runs before any AI call:

1. **Only Meta can call the webhook.** The X-Hub-Signature-256 check rejects any request not signed by Meta, and the webhook has an IP rate limit.
2. **Blocked numbers** are dropped at once, with no reply.
3. **Country filter:** only allowed country codes (+91 and +1 to start) can sign up.
4. **Signup gate:** in approval mode (the default for the family-and-friends phase), every new number needs the admin's approval; numbers on the allowlist and family members joining an existing household skip it. See Signup approval below. In open mode later, new signups are capped per day and the rest join a waitlist.
5. **New account probation:** for the first 24 hours a new account gets a lower daily limit, and photos and voice notes are limited.
6. **Burst limit per number:** more than 5 messages a minute are ignored.
7. **Daily message limit** per user (see Usage limits).
8. **Global AI spend cap:** if total AI cost for the day passes the cap, the bot switches to simple commands only (list, expiring, shopping list) and alerts you.
9. **Pattern alerts:** many new numbers sending the same text, or numbers in a sequence, are flagged and can be blocked in one step.

### Signup approval

New users ask to join and the admin approves or rejects each request from WhatsApp, so only people the admin knows get in.

1. Kiran shares the bot's number in a family or friends group.
2. A new number messages the bot. The bot asks only "What should I call you?" and replies: "Thanks Ravi, your request has been sent. You'll get a message once it's approved."
3. The admin number gets a request with a code, the short name, the WhatsApp profile name and a masked number, plus Approve and Reject buttons: "Signup request R-4821: Ravi (WhatsApp name: Ravi Kumar), +91 98•••••21, India."
4. **Approve:** the user gets "You're in!" and the rest of signup continues (country, language, allergies, help video).
5. **Reject:** the user gets "Sorry, your request wasn't approved." The number cannot send a new request for 24 hours (reject\_cooldown\_hours), and its messages are ignored during that time.

Flood protection:

- A number with a pending request does not create another one, however many messages it sends.
- At most 20 requests wait at once (max\_pending\_requests). Past that, new numbers get "We're not accepting new signups right now, please try later" and the admin gets one summary instead of one message each.
- Requests not answered within 48 hours expire (request\_expiry\_hours).
- Numbers on the allowlist are signed up straight away, with no request.
- A family member joining an existing household skips admin approval: the household's own members invite or approve them, up to 3 phone numbers per household.
- If approval comes more than 24 hours after the user's last message, the "You're in" message is sent as an approved Utility template.

All limits live in the same app\_settings table:

| Setting | Default | Meaning |
| --- | --- | --- |
| signup\_mode | approval | approval, open, or closed |
| max\_pending\_requests | 20 | Signup requests waiting for the admin at one time |
| request\_expiry\_hours | 48 | Pending requests older than this are dropped |
| reject\_cooldown\_hours | 24 | After a rejection, the number cannot request again for this long |
| max\_phones\_per\_household | 3 | Phone numbers that can share one household |
| household\_invite\_expiry\_hours | 24 | How long a family invite link or code works |
| allowed\_country\_codes | +91, +1 | Who can sign up |
| max\_new\_signups\_per\_day | 20 | New accounts per day in open mode; extra numbers go to the waitlist |
| new\_account\_daily\_limit | 3 | Daily message limit during the first 24 hours |
| burst\_limit\_per\_minute | 5 | Messages per number per minute |
| global\_daily\_ai\_cost\_cap | Set by you | AI spend per day before switching to simple commands |
| admin\_numbers | Your number | Numbers allowed to approve requests and use admin commands |

**Admin controls from WhatsApp:** from an admin number, you can send commands like "admin stats" (signups, messages and AI cost today), "admin block +91…", "admin pending" (list waiting signup requests), "admin allow +91…" (add to the allowlist), or "admin mode open".

**Tables added:**

| Table | Key fields | Purpose |
| --- | --- | --- |
| signup\_requests | code, phone, short\_name, profile\_name, country, status (pending, approved, rejected, expired), requested\_at, decided\_at, decided\_by, cooldown\_until | Signup requests and the admin's decisions |
| allowlist | phone, added\_by | Numbers approved in advance, no request needed |
| blocked\_numbers | phone, reason, blocked\_at, blocked\_by | Numbers that are ignored |
| signup\_waitlist | phone, first\_seen\_at, status | Numbers waiting when the daily signup cap is reached in open mode |

This also protects the WhatsApp number itself: Meta lowers a number's quality rating when people report it as spam. So the bot never starts conversations with numbers that have not signed up, and digests go only to active, opted-in users.

## Admin reports

Admins get usage, growth and AI cost reports in two places: quick numbers on WhatsApp, and a web dashboard for the full reports.

**Reports:**

| Report | What it shows |
| --- | --- |
| Users | Total users and households, new users per day, week and month, invite-code use, waitlist size |
| Active users | Daily, weekly and monthly active users (sent at least one message in the period), and retention of new users after 7 and 30 days |
| Messages | Total messages, average messages per active user per day, split by text, voice, photo, receipt and button |
| Top 20 users | The 20 most active users by average messages per active day over the last 7 or 30 days, with how often each hit the daily limit |
| AI usage and cost | Model calls, tokens and cost per day, per model (from OpenRouter) and per feature (chat, photo, receipt, recipe, guard); speech-to-text minutes and cost; average cost per active user |
| WhatsApp | Messages sent, template messages by category (Utility, Marketing) and their cost, delivery failures |
| Features | Scans, receipts, recipes asked, items used versus thrown away (the waste numbers), nudge and digest button responses |
| Safety and quality | Off-topic refusals, blocked numbers, limit hits, errors, feedback by status |

**On WhatsApp (admin numbers only):**

- "admin stats" for today, "admin stats week" or "admin stats month" for a period.
- "admin top 20" for the most active users.
- "admin cost" for AI and WhatsApp spend.
- An optional daily or weekly summary sent to the admin number at a set time (settings admin\_summary\_frequency and admin\_summary\_time), e.g. "Yesterday: 14 new users, 162 active, 6.3 messages per active user, AI cost $4.10."

**Web dashboard:** Metabase, an open-source dashboard tool, connected to PostgreSQL with a read-only database user. It needs no custom code for version 1, has charts, filters and CSV export, and is protected by a login. A custom admin page can replace it later if needed.

**Privacy in reports:** phone numbers are always masked, e.g. +91 98•••••21, shown with the display name and household ID. Reports never show message text, photos or allergy details.

**How the numbers are produced:** a nightly job rolls up usage\_daily, messages, users, notifications and feedback into a daily\_stats table, so reports are fast and cheap. AI cost per call comes from OpenRouter's usage data, stored per message and also visible in Langfuse or LangSmith traces.

| Table | Key fields | Purpose |
| --- | --- | --- |
| daily\_stats | date, new\_users, active\_users, messages, avg\_messages\_per\_active\_user, ai\_calls, ai\_tokens, ai\_cost, stt\_minutes, whatsapp\_template\_cost, limit\_hits, refusals, errors | One row per day for all reports |
| usage\_daily (new fields) | ai\_cost\_by\_feature (JSON), model | Cost per feature and model |

## Decisions and open questions

Decided:

- One phone number is one account; family members can share a household.
- Signup asks for a short name, country, language and food allergies; no diet questions.
- Locations are pantry, fridge and freezer.
- Items are saved automatically when read with confidence; the bot asks only when unclear.
- Daily digest by default.
- Grocery receipt scanning is in version 1.
- Receipt review uses buttons and text or voice replies in version 1; the WhatsApp Flow form is version 2.
- No paid barcode database for now: Open Food Facts, the own catalog and photo reading. The "product not found" rate is tracked in admin reports and reviewed after a month.
- Subscription plans are decided at the public launch, based on admin report data.
- The embedding model has its own configuration (provider, base URL, API key, model, dimensions), separate from the chat models, so it can move between OpenRouter and any provider without code changes.
- Technology: RQ for the job queue, Langfuse for monitoring, Railway or Render for hosting with managed PostgreSQL and Redis.
- WhatsApp templates for nudges and alerts are worded as Utility, not Marketing, and folded into the daily digest where possible.

All design questions are closed, and nothing blocks the start of the build.

- Speech-to-text starts with Sarvam AI. If testing shows poor results, about 20 real voice notes are compared on Google Speech-to-Text and an audio model through OpenRouter, and the provider is switched through its settings.

## Version 2 roadmap

All features deferred from version 1 are collected here.

| Feature | Notes |
| --- | --- |
| WhatsApp Flow receipt review | In-chat checklist form to tick items and change locations, replacing the button review |
| Grocery deal alerts | See below |
| Weekly digest option | Alongside the daily default |
| Diet preferences for recipes | Veg, non-veg, egg, Jain, set any time (not at signup) |
| Paid barcode database | UPCitemdb or Go-UPC, only if the "product not found" rate stays high |
| Subscriptions and open signup | Paid plans with their own limits; open signup mode with the daily signup cap and waitlist |
| Custom admin page | Replaces Metabase if the dashboard needs more than it offers |
| Production WhatsApp setup | Production numbers, permanent token, approved templates in every language |

**Grocery deal alerts.** The hard part is getting deal data, not the AI.

- **Focused, not a daily blast:** the bot flags deals only on items in the user's shopping list or low-stock staples, inside the existing digest.
- **Sources to start with:** Amazon and Walmart affiliate product APIs, which include prices and may earn a small commission. Costco has no public API. Weekly flyer services such as Flipp cover many US stores by ZIP code but need a paid partnership. Scraping store websites usually breaks their terms and breaks often, so it is out.
- **India:** Amazon's affiliate API works. Instamart, Blinkit, Zepto and BigBasket have no public deal APIs, so local coverage will be weak at first.
- **WhatsApp rules:** deal content counts as a Marketing template, the most expensive kind, and users must opt in explicitly. Deals stay off by default, with an opt-in setting per user.
