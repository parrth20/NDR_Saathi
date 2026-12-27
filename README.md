# NDR Saathi

Rescues failed cash-on-delivery shipments for Dellivery. Each failed attempt (NDR) becomes a
WhatsApp-style chat in the customer's language: English, Hinglish, Hindi or Tamil. The agent fixes
what it can (new slot, corrected address, pay online) and writes the result back to the TMS, safely.
The ops desk sees every chat, can take one over, and sees how many shipments were rescued.

- Discovery note: [docs/discovery.md](docs/discovery.md)
- Design: watcher → queues → transformer → writer

<img width="5010" height="2598" alt="image" src="https://github.com/user-attachments/assets/f748aff6-b4cf-4c97-aa18-c3a3855ece24" />





## Run locally

```bash
cp .env.example .env              # then fill in the change-me values
docker compose up -d --build
docker compose exec api python manage.py migrate
docker compose run --rm api python manage.py test
curl http://127.0.0.1:8010/healthz   # ok
```

### Check against the live TMS sandbox
Create a sandbox key (`POST /v1/sandbox/tenants {"name": "..."}`), put it in `.env` as
`TMS_DEV_API_KEY`, then:

```bash
docker compose run --rm api python manage.py tms_check --pages 2   # ... TMS CHECK PASSED
```

## How we talk to the TMS (requirement M2)
| Problem | What we do | Where |
|---|---|---|
| 30 requests/min per key | One sliding-window limit in Redis, shared by every worker; polling may use only 20/min so writes always have room | `rescue/ratelimit.py` |
| Random 500s, timeouts | Retry up to 6 times with exponential backoff + jitter; 429 waits `Retry-After` | `rescue/tms.py` |
| Bad input (422 `BAD_DATE`, `BAD_PINCODE`) | No retry; the TMS error code goes back to the agent or ops | `rescue/tms.py` |
| Paginated feed | Follow `next_page` until `null`; a failed page is retried, never skipped | `TmsClient.iter_open_ndrs` |
| Double re-attempts | Outbox row per NDR + action (database constraint); `Idempotency-Key` = sha256 of the payload, reused on every retry | `rescue/writeback.py` |
| TMS applied the write but lost the reply | Read the shipment: our change is there → `verified`; not there → retry later | `writeback.send_write` |

We found in the sandbox that the TMS only dedupes the **same** key: a second write with a new key books a
second re-attempt. That is why the outbox constraint matters.

## How the agent decides (Phase 3)
| Step | Where | Notes |
|---|---|---|
| Read the message | `rescue/nlp.py` | Rules for English, Hinglish, Hindi, Tamil: day, slot, address, pincode, STOP, abuse. Free and instant. |
| Only if rules can't tell | `rescue/llm.py` | Claude Haiku picks one label from a fixed list (JSON schema). Optional: no key = rules only. |
| Decide and check | `rescue/agent.py` | Dates (today to +3, no Sunday), pincode check with the TMS, read the fix back, write only after "yes". |
| Reply | `rescue/replies.py` | Fixed templates per language. The LLM never writes to the customer, so it can't promise refunds or discounts. |

Privacy and safety:
- Only masked text reaches the LLM (`rescue/pii.py`): no name, phone, address, landmark or pincode. Same for the timeline.
- Prompt injection can't do harm: the LLM output is a label, checked against a list, and every write still needs the customer's "yes".
- STOP is checked before anything else. It is written to the TMS and stored by phone hash. After it, we never message that number again.
- Messages are cut at 1000 characters. Two unclear replies hand the chat to ops.

Eval on the 300 sample chats (fake TMS, nothing booked):
```
docker compose run --rm api python manage.py eval_samples          # rules only
docker compose run --rm api python manage.py eval_samples --llm    # + Claude Haiku
```
Rules only: 282/300 (94%). Every miss is an off-topic message ("who won the match?"), which needs the LLM.

## Queues and workers (Phase 4)
| Queue | Role | Job | Runs |
|---|---|---|---|
| `ndr_jobs` | Watcher | `poll_tms`: new NDRs become a chat with an opener | every 60 s (beat) |
| `ndr_jobs` | Watcher | `nudge_silent_chats`: one reminder after 30 min, ops after 120 more | every 60 s |
| `message_jobs` | Transformer | `process_message`: customer message to agent to reply (+ write) | per message |
| `write_jobs` | Writer | `retry_writes`: resend writes the TMS did not confirm | every 60 s |

Every job is safe to run twice: NDRs are upserted, one chat per NDR, a chat is locked while a
message is handled, a repeated `client_msg_id` is ignored, and writes go through the outbox.
Scale with `docker compose up -d --scale worker=3`. Polling covers only the keys in `TMS_POLL_API_KEYS`.

API:
```
GET  /api/chat/<token>                        customer chat (token = 22 random chars)
POST /api/chat/<token>/messages               {"text", "client_msg_id"} -> 202, rate limited per IP
POST /api/eval/conversations                  {"awb", "tms_api_key"} -> {"conversation_id", "messages"}
POST /api/eval/conversations/<id>/messages    {"text"} -> {"messages"}, after the TMS write
```
The eval hooks exist only with `EVAL_HOOKS=1`; otherwise they return 404.

## Customer page and ops console (Phase 5)
| URL | Who | What |
|---|---|---|
| `/c/<token>` | customer | WhatsApp-style chat, polls every 4 s |
| `/ops/` | ops (staff login) | all chats, filter by state, reason, language, brand, AWB |
| `/ops/c/<id>` | ops | chat, shipment, TMS writes, timeline; take over, reply, hand back, mark resolved |
| `/ops/metrics` | ops | rescued %, RTO %, opt-outs, handoffs, median time to resolve, LLM cost per rescue, per brand |

Create an ops login: `docker compose exec api python manage.py createsuperuser`.

Safety: no inline scripts and a strict Content-Security-Policy, so injected text can't run code. Messages
are shown with `textContent`. The phone is masked in the console. Ops can't message a customer
who sent STOP. 10 wrong passwords from one IP lock login for 15 minutes. Every ops action is on the timeline.

## Status
- [x] Phase 1: project skeleton, data model, discovery note
- [x] Phase 2: TMS client (rate limit, retries, pagination, idempotent writes)
- [x] Phase 3: conversation agent (4 languages, PII masking, rules, LLM), eval on 300 samples
- [x] Phase 4: watcher, listener, writer, 3 queues, eval hooks
- [x] Phase 5: customer chat page + ops console
- [ ] Phase 6: nginx + deploy
