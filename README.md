# NDR Saathi

Rescues failed cash-on-delivery shipments for Dellivery. Each failed attempt (NDR) becomes a
WhatsApp-style chat in the customer's language: English, Hinglish, Hindi or Tamil. The agent fixes
what it can (new slot, corrected address, pay online) and writes the result back to the TMS, safely.
The ops desk sees every chat, can take one over, and sees how many shipments were rescued.

- Discovery note: [docs/discovery.md](docs/discovery.md)
- Design: watcher → queues → transformer → writer

![High-level design](docs/hld.png)

Editable source: [docs/hld.excalidraw](docs/hld.excalidraw) (open at excalidraw.com).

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

## Status
- [x] Phase 1: project skeleton, data model, discovery note
- [x] Phase 2: TMS client (rate limit, retries, pagination, idempotent writes)
- [ ] Phase 3: conversation agent (4 languages, PII masking, rules, LLM), eval on 300 samples
- [ ] Phase 4: watcher, listener, writer, 3 queues, eval hooks
- [ ] Phase 5: customer chat page + ops console
- [ ] Phase 6: nginx + deploy
