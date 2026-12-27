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

## Status
- [x] Phase 1: project skeleton, data model, discovery note
- [ ] Phase 2: TMS client (rate limit, retries, pagination, idempotent writes)
- [ ] Phase 3: conversation agent (4 languages, PII masking, rules, LLM), eval on 300 samples
- [ ] Phase 4: watcher, listener, writer, 3 queues, eval hooks
- [ ] Phase 5: customer chat page + ops console
- [ ] Phase 6: nginx + deploy
