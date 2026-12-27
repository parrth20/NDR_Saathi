# NDR Saathi: architecture

What a new engineer needs to understand, run, change and operate the system.

## 1. What it does

When a cash-on-delivery shipment fails (an NDR: non-delivery report), NDR Saathi opens a
WhatsApp-style chat with the customer in their language (English, Hinglish, Hindi in Devanagari,
Tamil). It finds out what went wrong and fixes it:

| Customer wants | Fix written to the TMS |
|---|---|
| Delivery on another day / time | re-attempt (today to +3 days, no Sundays, morning / afternoon / evening) |
| To correct the address | address update (pincode checked with the TMS first, landmark required) |
| To pay online instead of cash | switch to prepaid (TMS sends a payment link) |
| Never ordered it / doesn't want it | return to origin (RTO) |
| STOP | opt-out; never messaged again |

Every fix is read back to the customer and written only after an explicit "yes". The ops desk
sees every chat, can take one over, and tracks the pilot metrics.

## 2. System overview

```mermaid
flowchart LR
    TMS[(Dellivery TMS)]
    Customer([Customer browser])
    Ops([Ops desk])

    subgraph Server["One server · docker compose"]
        nginx[nginx<br/>HTTPS · rate limits]
        api[API · Django + gunicorn<br/>Listener]
        beat[Celery beat<br/>clock]
        worker[Celery worker<br/>Watcher · Transformer · Writer]
        redis[(Redis<br/>3 queues + cache)]
        db[(Postgres<br/>all state)]
    end

    LLM[Claude Haiku<br/>optional, masked text only]

    Customer -->|chat page + JSON API| nginx
    Ops -->|ops console| nginx
    nginx --> api
    api -->|message_jobs| redis
    beat -->|ndr_jobs · write_jobs| redis
    redis --> worker
    worker -->|poll NDRs · pincodes · writes| TMS
    worker -.->|only when rules can't tell| LLM
    api --> db
    worker --> db
```

Four roles, three queues:

| Role | Where | Job | Queue |
|---|---|---|---|
| **Watcher** | `rescue/tasks.py` `poll_tms`, `nudge_silent_chats` | Pull new NDRs every 60 s, open one chat each; one reminder after 30 min of silence, then hand to ops | `ndr_jobs` |
| **Listener** | `rescue/api.py`, `rescue/ops.py` | Customer chat API, ops console, eval hooks | (HTTP) |
| **Transformer** | `rescue/agent.py` via `process_message` | One customer message → understand → decide → reply (+ write) | `message_jobs` |
| **Writer** | `rescue/writeback.py`, `retry_writes` | Send fixes to the TMS through an outbox; retry what wasn't confirmed | `write_jobs` |

Every job is safe to run twice (see §5), so any job can be retried and any queue can get more
workers without coordination.

## 3. Life of a failed delivery

```mermaid
sequenceDiagram
    participant T as TMS
    participant W as Watcher
    participant C as Customer
    participant L as Listener (API)
    participant A as Transformer (agent)
    participant O as Outbox / Writer

    W->>T: GET /v1/ndr?status=open (paged)
    W->>W: upsert NDR, open chat, send opener
    C->>L: POST /api/chat/<token>/messages
    L->>L: save message (shown at once)
    L->>A: queue message_jobs
    A->>A: rules → (LLM if unclear) → state machine
    A-->>C: "Re-attempt Mon 28 Dec, evening. Correct?"
    C->>L: "yes"
    A->>O: queue_write (one row per NDR + action)
    O->>T: POST /v1/shipments/<awb>/reattempt + Idempotency-Key
    T-->>O: 200 (or lost reply → read shipment to verify)
    A-->>C: "Done! Booked for Mon 28 Dec, evening."
```

Conversation states: `new → asked → collecting → confirming → writing → resolved`, plus
`handed_to_ops`, `taken_over` (a person is chatting), `opted_out` and `closed` (after abuse).
In `opted_out`, `closed`, `taken_over` and `handed_to_ops` the bot stays silent.

## 4. The agent: rules first, LLM last, code decides

```
customer text ──► nlp.parse (rules, 4 languages) ──► clear intent? ──yes──► agent state machine ──► replies.py template
                                                      │ no
                                                      ▼
                                pii.mask ──► llm.classify (Claude Haiku: one label from a fixed list)
```

- **Rules** (`rescue/nlp.py`): language, day ("parso", "நாளை மறுநாள்"), slot (skipping negated
  ones: "not morning, evening" → evening), address line / landmark / pincode, yes / no (any
  negation means no), STOP, abuse, discount asks. Free, instant, deterministic.
- **LLM** (`rescue/llm.py`): Claude Haiku, called only when the rules can't tell. It returns one
  label (`reschedule`, `off_topic`, `yes`, ...) through a JSON schema, which the code checks again.
  It never writes customer-facing text and never triggers a write. Optional: with no
  `ANTHROPIC_API_KEY` the system runs on rules alone.
- **Decisions** (`rescue/agent.py`): dates in the configured time zone, allowed days and slots,
  pincode validation via the TMS, read-back before every write, booking changes after "done"
  go to ops (a second write could double-book).
- **Replies** (`rescue/replies.py`): fixed templates per language. So no reply can promise a
  refund, discount or free delivery, and prompt injection has nothing to steer.

Guard rails, checked in this order on every message: silent states → STOP → abuse →
discount asks → the normal flow.

## 5. Talking to the TMS safely

The TMS is rate limited (30 requests/min per key), returns random 5xx, and sometimes loses the
reply to a write that succeeded. Its dedupe works only on the same `Idempotency-Key`.

| Concern | How |
|---|---|
| Rate limit | Redis sliding window shared by all workers (`rescue/ratelimit.py`); reads may use 2/3, writes always have room |
| Errors | Retry 5xx / timeouts / 429 (honouring `Retry-After`) with backoff + jitter; 4xx raised with the TMS error code (`rescue/tms.py`) |
| Never double-book | Outbox table `TmsWrite` with `UNIQUE(ndr, action)`; the idempotency key is a hash of the payload, reused on every retry |
| Lost replies | After retries run out, read the shipment; if our change is there, mark the write `verified` |
| Rejected input | `BAD_DATE` / `BAD_PINCODE` → ask the customer again; a rejected row may be replaced, a sent one never |
| Crashes | Customer messages are saved before processing; a sweeper re-queues any left unhandled for 2 min. Re-running is safe because of the outbox and idempotency key |

## 6. Data model (Postgres)

| Table | Holds | Key constraint |
|---|---|---|
| `TmsAccount` | one TMS API key | unique key |
| `Ndr` | one failed attempt, as read from the TMS | `UNIQUE(account, ndr_id)` |
| `Conversation` | the chat for one NDR: state, language, pending fix, outcome | one per NDR; random 22-char `token` is the chat link |
| `Message` | one chat line (agent / customer / ops), `handled_at` | `UNIQUE(conversation, client_msg_id)` stops double taps |
| `TmsWrite` | outbox row: action, payload, idempotency key, status, tries | `UNIQUE(ndr, action)` |
| `TimelineEvent` | append-only history per shipment (masked) | — |
| `OptOut` | phones that sent STOP, stored as SHA-256 of the number | primary key = hash |
| `LlmCall` | tokens, ₹ cost and latency of each LLM call | — |

## 7. Privacy and security

- **PII never leaves to the LLM**: names, phone numbers, addresses, landmarks, pincodes and long
  numbers are masked first (`rescue/pii.py`). The timeline stores the masked text only.
- **STOP is final**: written to the TMS, stored by phone hash, checked before every message,
  including human replies from the ops console.
- **Web**: HTTPS only (HSTS), strict Content-Security-Policy with no inline scripts, all text
  rendered as text, CSRF on every form, chat links are unguessable tokens, phones masked in the
  console.
- **Abuse limits**: nginx per-IP limits plus Django throttles (chat 20 messages/min per IP); 10
  wrong passwords lock login for 15 minutes; requests over 64 KB refused; messages cut at 1000
  characters.
- **Server**: only ports 80/443 public; SSH by key only and from the admin IP; no root login;
  firewall + fail2ban + automatic security updates; Postgres and Redis not exposed.
- **Secrets** live only in the server's `.env` (mode 600), never in git. The hackathon eval hooks
  exist only when `EVAL_HOOKS=1`.

## 8. Deployment and CI/CD

```mermaid
flowchart LR
    dev[git push main] --> ci[GitHub Actions<br/>migrations check · tests · 300-chat eval ≥ 90% · Docker build]
    ci -->|green| check
    subgraph server[Server]
      timer[systemd timer, every 2 min] --> check{new commit<br/>and CI green?}
      check -->|yes| deploy[pull · build · swap containers · migrate · reload nginx]
      check -->|no| skip[wait]
    end
```

- **Pull, not push**: the server deploys itself (`ops/autodeploy.sh`). GitHub holds no SSH key,
  and port 22 stays closed to the internet. A failed build leaves the old containers running.
- **One server**: `docker compose` runs nginx, api (gunicorn, 2 workers × 4 threads), worker,
  beat, Redis (AOF on) and Postgres. Static files are served by WhiteNoise.
- **Bootstrap** (`ops/bootstrap.sh`, re-runnable): Docker, firewall, swap, SSH hardening, Let's
  Encrypt certificate with auto-renewal, `.env` with random secrets, nightly `pg_dump` kept 7 days,
  the auto-deploy timer.
- **Manual deploy** is still possible with `./deploy.sh`.

## 9. Configuration

Everything per server or per region comes from `.env` (see `.env.example`). India is the default,
and changing region needs no code change:

| Setting | Default |
|---|---|
| `APP_TIME_ZONE` | `Asia/Kolkata` (delivery days are counted here) |
| `APP_LANGUAGES` | `en,hinglish,hi,ta` |
| `APP_REATTEMPT_MAX_DAYS_AHEAD` / `APP_NO_DELIVERY_WEEKDAYS` | `3` / `6` (Sunday) |
| `APP_DELIVERY_SLOTS` / `APP_SLOT_START_HOURS` | morning, afternoon, evening / 9, 12, 16 |
| `APP_REMINDER_AFTER_MIN` / `APP_HANDOFF_AFTER_MIN` | 30 / 120 |
| `TMS_RATE_PER_MIN`, `TMS_POLL_API_KEYS` | 30, keys the Watcher polls |
| `ANTHROPIC_API_KEY`, `LLM_MODEL` | empty (rules only), `claude-haiku-5-5` |

## 10. Scaling path

| Stage | Change | Code change |
|---|---|---|
| Now | One server runs everything | — |
| More chats | More worker processes: `docker compose up -d --scale worker=3`, or one worker service per queue | none |
| More traffic | Second API server added to the nginx `upstream` block | none |
| Bigger data | Postgres to a managed database, Redis to a managed Redis | env only |
| Real-time intake | Replace polling with a TMS webhook into the Listener | small |

Known ceilings, marked `ponytail:` in the code: the outbox row and the conversation are locked
during the TMS call (fine per conversation, revisit at high volume), and the Watcher re-reads
every open NDR each sweep.

## 11. Testing and evaluation

- **Unit and integration tests** (`rescue/tests/`): models and constraints, TMS client (retries,
  429, pagination, idempotency) against a flaky fake TMS, agent flows in all four languages,
  privacy masking, LLM output validation, queues and reminders, eval hooks, ops console access,
  and each bug found in review.
- **Eval** (`python manage.py eval_samples`): replays the 300 sample conversations against a
  fake TMS and scores outcome accuracy, reply language and LLM cost per rescued shipment.
  Rules only: 94%; the misses are off-topic messages that need the LLM. CI fails below 90%.
- **Live check** (`python manage.py tms_check`): reads, pincodes and an idempotent write against
  the real sandbox.

## 12. Repository map

```
saathi/            Django project: settings (all from .env), urls, Celery app
rescue/
  models.py        data model (§6)
  tms.py           TMS client · ratelimit.py shared rate limit · writeback.py outbox
  ingest.py        TMS record → Ndr row
  nlp.py           rules · pii.py masking · llm.py Haiku fallback
  agent.py         state machine · replies.py templates in 4 languages
  tasks.py         Celery jobs (Watcher, Transformer, Writer)
  api.py           chat API + eval hooks · ops.py console · activity.py readable timeline
  templates/ static/   console and chat UI (no JS framework)
  management/commands/  eval_samples, tms_check
  tests/
nginx/             reverse proxy config
ops/               bootstrap, auto-deploy, backup, systemd units
.github/workflows/ CI
eval/              the 300 sample conversations
docs/              discovery note, design diagram
```

## 13. Not built yet

- Delivery outcome from the TMS, needed for "re-attempt success" in metrics.
- Real WhatsApp delivery of the opener and replies (today the customer uses the chat link).
- Voice calls.
- Per-brand settings (tone, allowed fixes).
- A TMS webhook instead of polling.
