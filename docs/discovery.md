# Discovery note: NDR Saathi for Dellivery

Sources: client brief (Ritu Malhotra), the kick-off call (Ritu, Karan, Fatima), the pilot pack
(2,000 NDR events, 300 sample conversations) and the TMS sandbox docs.

## The problem in one line
18% of cash-on-delivery orders fail on the first attempt. 31% of the pilot brands' failed
orders end as returns (RTO), costing the brand ₹150–200 each. The desk reaches only 35% of
customers, usually too late.

## Users
| Who | What they need from us |
|---|---|
| Customer (COD buyer) | A quick, polite chat in their language: English, Hinglish (Roman script), Hindi (Devanagari), Tamil |
| NDR desk agents (40, Gurugram; lead: Fatima) | One screen with every chat, the ability to take over, and fewer cold calls |
| Head of last-mile ops (Ritu) | Fewer RTOs, rescue numbers, and cost per rescued shipment for finance |
| TMS team (Karan) | No load spikes, no duplicate writes, and the 30 req/min key limit respected |
| Brands (Plum, boAt, Wakefit ...) | No promises in their name: no refunds, discounts or free delivery |

## How it works today
1. The courier marks the attempt failed, and an NDR appears in the TMS.
2. The desk exports NDRs to a spreadsheet and calls customers by hand.
3. They reach about 35% of customers, often after the courier has already marked the shipment for return.
4. Fixes are typed into the TMS by hand. Mistakes happen, including a past double re-attempt and an
   unapproved 10% discount.

## What the data says (pilot pack)
- **Failure reasons:** not reachable 38%, address issue 23%, refused 13%, asked for later
  14%, cash not ready 12%.
- **Languages in samples:** English 31%, Hinglish 29%, Hindi 23%, Tamil 16%.
- **Expected outcomes in samples:** re-attempt, address update (incl. a wrong pincode to reject),
  prepaid switch, RTO, plus edge cases: no reply, STOP, abuse, off-topic, discount request.

## Success metrics
| Metric | Today | Pilot target (4 weeks) | How we measure |
|---|---|---|---|
| RTO rate, pilot brands | 31% | < 24% | TMS outcome per AWB, rolling 7 days |
| Re-attempt success | n/a | > 70% | Delivered on the re-attempt we booked |
| Median time to resolve | hours–days | < 2 h | first message → fix written in the TMS |
| First contact | often after RTO | < 30 min after the failed attempt | `attempted_at` → first message |
| Cost per rescued shipment | desk time | < ₹10 | LLM tokens x price / rescued count |
| Safety | — | 0 double re-attempts, 0 messages after STOP, 0 promises | timeline + automated checks |

"Rescued" means the conversation ended in a re-attempt, an address fix or a prepaid switch, and the TMS accepted it.

## Scope (pilot)
- All 5 failure reasons, in 4 languages, on a WhatsApp-style web chat.
- **Fixes:**
  - new slot (today to +3 days, no Sundays, morning/afternoon/evening);
  - corrected address (house number, landmark, pincode checked with the TMS);
  - switch to prepaid (the TMS sends the payment link);
  - RTO when the customer insists they never ordered it.
- One reminder when the customer doesn't reply, then hand-off to the desk.
- Polite close on abuse.
- STOP → opt-out in the TMS, and the customer is never messaged again.
- Write-back to the TMS: rate-limited, retried, idempotent.
- A full timeline per shipment.
- Ops console: live list, filters, conversation view, human takeover, metrics.

## Not in scope (and why)
- **Real WhatsApp Business API:** needs Meta approval. The web chat is the stand-in, and the channel is a plug-in.
- **Refunds, discounts, free delivery:** never offered, by brand rule.
- **Creating payment links:** the TMS owns this.
- **Voice calls:** a bonus, only if time is left.
- **Changing courier routing or the TMS itself.**

## Risks and how we handle them
| Risk | Mitigation |
|---|---|
| Double re-attempt (couriers get penalised) | One outbox row per NDR + action; the same `Idempotency-Key` on every retry; check the shipment before giving up |
| TMS slow, 500s, lost replies, 30 req/min | One shared rate limiter for all workers; backoff on 5xx/429; polling as the source of truth (the webhook drops events) |
| Wrong reschedule (date misread) | Code, not the LLM, computes the date; every fix is read back and needs a "yes" first |
| PII reaching a third-party LLM (legal) | Phone, name and address are masked before any LLM call; addresses are parsed by local rules; logs are masked |
| False promises | Replies come from vetted templates per language; the LLM only classifies |
| Messaging after STOP | STOP is checked before the LLM; opt-out is stored by phone hash and checked before every send |
| Abusive or off-topic customers | Close politely or steer back; no write-back |
| "I never ordered this" (sometimes a family member ordered) | Ask once; if they insist, confirm and mark RTO; don't argue |

## Open questions for the client
1. After an address fix, should we also book a re-attempt, or does the TMS reschedule by itself?
2. The webhook payload format: Karan to share a sample.
3. Which hour counts as "too late" for today's slot? We assume none after 2 pm for the evening slot.

## Week 1 of a real rollout: what we would watch
- Reach rate and median first-contact time, per brand and language.
- Share of chats handed to the desk, with a top-5 list of reasons (to improve the flows).
- **Wrong-outcome rate:** a weekly sample of 50 chats, reviewed by Fatima's team.
- Duplicate writes (must be 0), opt-out violations (must be 0), and ₹ per rescue.
