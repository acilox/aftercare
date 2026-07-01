# aftercare

[![CI](https://github.com/acilox/aftercare/actions/workflows/ci.yml/badge.svg)](https://github.com/acilox/aftercare/actions/workflows/ci.yml)

A self-hosted post-purchase resolution agent: it reads an inbound customer
message ("where's my order?", "this arrived cracked", "I want a refund"),
pulls the real order and carrier facts, finds the governing policy clause,
and resolves the case end-to-end — a tracking answer, an exchange, a carrier
claim, a save-the-sale offer, or a refund — **with every decision cited to
the order fact and policy clause behind it**, a return-abuse check, a
human-in-the-loop gate on anything risky, an immutable audit trail, and an
eval harness that backtests the agent against labeled cases.

This is the **Aftercare** demo in the [Acilox Agent Studio](../demo-studio)
— one of five vertical agents built on a single shared spine
(ingest → hybrid retrieval → agent loop → typed scope contract → policy
engine → HITL → audit → eval). It is intentionally not "a support chatbot":
the agent owns the outcome, prices it (refund avoided, containment), and
shows its work.

## Problem domain

Post-purchase tickets — WISMO ("where is my order"), returns, exchanges,
damaged items, and lost parcels — are the highest-volume, lowest-margin
queue in ecommerce. They're also where the money leaks: a refund issued when
a free exchange would have saved the sale, a reship on a parcel that was
actually delivered, a serial returner refunded on autopilot. Generic
support bots deflect FAQs but don't *resolve* — they can't read the order,
can't cite the policy, and can't be trusted to issue money.

This repo is a reference implementation of an agent that resolves the queue:

- **Intent + facts first.** A transparent classifier labels the message
  (WISMO / return / exchange / damaged / claim) and the agent pulls the
  order, line items, value, and full carrier scan history before deciding
  anything.
- **Lost-parcel detection.** If carrier tracking shows no scan for ≥ 7 days,
  a WISMO becomes a proactive carrier claim + reship — before the customer
  has to ask twice.
- **Evidence-cited decisions.** Every resolution names the order facts and
  the exact policy clause (`§4.1 Lost in transit`) it relied on. No citation,
  no auto-action.
- **Save-the-sale before refund.** An exchange or store-credit offer (at a
  small uplift) is computed and surfaced before any cash refund, with the
  refund-avoided value tracked as a KPI.
- **Return-abuse guardrail — a scored signal, not a counter.** A continuous
  risk score blends absolute return **volume** with the return **rate** (returns
  ÷ orders), so a loyal 40-order customer with 4 returns clears while a 4-order
  customer with 3 returns is flagged — the case a raw count line gets backwards.
  Crossing the score threshold routes to a human regardless of intent.
- **Policy-gated autonomy.** A first-match-wins YAML routing policy decides
  auto vs. human review: big refunds (over a settings-driven threshold),
  escalations, low confidence, and abuse flags all hold for a person. Every
  refund / replacement / claim is gated on both the policy window (measured from
  **delivery**) and the abuse score.
- **Immutable audit.** Every action — agent or human — is written to a
  SHA-256 hash-chained log that detects any tampering with history.
- **Eval harness.** A labeled synthetic corpus is the single source of truth
  for *both* the seed and the ground truth, so the demo and the backtest can
  never drift. `aftercare eval` reports intent accuracy, policy-decision
  correctness, route accuracy, containment, citation precision, and abuse
  precision/recall **over an adversarial population** — with the
  **separation margin** between the weakest abuser and the strongest legitimate
  customer and a **false-abuse-flag gate at 0**.
- **Mock-first.** Every connector (Shopify / helpdesk / carrier) and the LLM
  default to deterministic mocks, so the whole thing runs end-to-end with
  **zero API keys and zero real store credentials.**

## Architecture

```mermaid
flowchart LR
  A[Inbound message<br/>email / chat / helpdesk] --> B[Intent classifier]
  B --> C[Order + carrier facts<br/>commerce / tracking adapters]
  C --> D[Hybrid retrieval<br/>structured → lexical + vector RRF]
  D --> E[Agent loop<br/>classify · track · retrieve · risk · resolve]
  E --> F[(CaseScope<br/>typed contract)]
  F --> G[Policy engine<br/>first-match-wins YAML]
  G -->|auto| H[Execute action<br/>refund · exchange · claim · credit]
  G -->|hitl| I[Review queue]
  H --> J[(Hash-chained audit log)]
  I --> J
  F --> K[Eval harness<br/>backtest vs. labeled cases]
  J --> L[Operator console]
```

The agent emits a typed **`CaseScope`** — the structured artifact every
Studio agent produces (Tend's `JobScope`, Frontline's `ServiceScope`, …).
It carries the intent + confidence, the resolved order state, the policy
evaluation with its cited clause, the resolution plan, any save offer, and
the risk assessment. The policy engine routes on the scope; the console
renders it; the eval harness scores it.

## Layout

```
src/aftercare/
  config/         pydantic-settings + structlog setup
  db/             SQLAlchemy 2.0 base, engine, session_scope, bootstrap
  models/         tenants, users, customers, orders, tracking_events,
                  cases, case_messages, policy_clauses, policy_versions,
                  resolutions, save_offers, abuse_signals, review_tasks,
                  eval_runs, eval_cases, audit_logs, connector_accounts
  security/       Fernet credential cipher, bcrypt passwords
  contracts/      CaseScope + OrderState, PolicyEval, ResolutionPlan,
                  SaveOfferPlan, RiskAssessment (the typed artifact)
  providers/      intent classifier (mock-first, whole-word; LLM behind USE_LLM)
  scoring.py      continuous return-abuse risk score (volume + rate)
  mcp_server.py   optional Model Context Protocol server (read-only resolution tools)
  retrieval/      deterministic embeddings + hybrid retriever
                  (structured applicability → lexical + vector, RRF-fused)
  adapters/       Protocol bases + mock + live + registry:
                  commerce (refund/exchange/credit/label),
                  tracking (open_claim), helpdesk (send_reply)
  agent/          steps (classify · track · retrieve · risk · resolve),
                  loop (build_case_scope), runner (route + execute + audit)
  policy/         first-match-wins routing engine + DEFAULT_RULES
  services/       hash-chained audit log (write + verify_chain)
  synthetic/      deterministic store + cases (seed AND eval ground truth)
  eval/           metrics + backtest harness
  api/            FastAPI console (dashboard, cases, Resolution View,
                  review, eval, sources, audit) + Jinja2 + HTMX
  cli/            Typer CLI: version, db-init, demo, eval, serve, worker, mcp

policies/         routing.yaml (mirrors DEFAULT_RULES; per-tenant override)
tests/            unit + integration (end-to-end resolve + route)
```

## Stack

- Python 3.11+ (dev venv on 3.12)
- FastAPI · Uvicorn · Jinja2 · HTMX
- SQLAlchemy 2.0 · Alembic · PostgreSQL 16
- Redis 7 · RQ (production async path; the demo resolves inline)
- pydantic 2 · pydantic-settings · structlog
- cryptography (Fernet) · bcrypt
- httpx · tenacity · PyYAML
- Typer · Rich
- pytest · ruff · black · mypy
- Optional `llm` extra: anthropic · sentence-transformers

## Quickstart

The demo needs only a local PostgreSQL. No Docker, no Redis, no API keys.

### 1) Set up the environment

```
cp .env.example .env
make install
```

`.env.example` keeps `CONNECTOR_MODE=mock` and `USE_LLM=false`, so the
platform runs end-to-end with deterministic mocks. Point `POSTGRES_*` at any
local Postgres — the demo creates the database if it's missing.

### 2) Seed a synthetic store + resolve every case

```
make demo
```

This rebuilds a clean schema, seeds the `lumen` demo brand with a 6-clause
return/warranty policy and 10 inbound cases — including a loyal high-volume
customer who must **not** flag and a low-order serial returner who must — then
resolves each one end-to-end and prints the result table (intent, action, route,
cited clause, refund avoided, confidence). Re-running is reproducible by default;
pass `--keep` to preserve existing data.

### 3) Backtest the agent

```
make eval
```

Backtests the agent over the labeled synthetic corpus and prints metrics
(intent accuracy, policy-decision correctness, route accuracy, containment,
citation precision, abuse precision/recall with its false-flag count and
separation margin), then lists any case that
diverged from ground truth.

### 4) Explore the operator console

```
make serve
```

Open `http://localhost:8000`:

- **Dashboard** — containment, WISMO share, refund avoided, abuse count.
- **Cases** → **Resolution View** — the message, the resolved order +
  tracking timeline, the cited policy clause, the action, and the save offer.
- **Review** — the HITL queue; approve a held case (writes to the audit log).
- **Eval** — the latest backtest run, case by case.
- **Sources** — which adapters are live vs. mock.
- **Audit** — the hash-chained log with a chain-integrity check.

## CLI

```
aftercare --help
aftercare version
aftercare db-init              # create the database (if missing) + all tables
aftercare demo                 # clean rebuild + seed + resolve every case
aftercare demo --keep          # seed/resolve without resetting the schema
aftercare eval                 # backtest over labeled synthetic cases
aftercare serve                # run the FastAPI operator console
aftercare worker               # RQ worker (production async path)
aftercare mcp                  # Model Context Protocol server (needs the [mcp] extra)
```

## Routing policy

Autonomy is governed by a first-match-wins policy (`policies/routing.yaml`,
mirroring the built-in `DEFAULT_RULES`). An empty `when:` always matches, so
the last rule is the default; no match fails safe to human review.

```yaml
rules:
  - id: abuse-to-human
    when: { abuse_flag: true }
    route: hitl
    reason: "return abuse flagged"
  - id: escalations-to-human
    when: { action: escalate }
    route: hitl
    reason: "policy exception / ineligible"
  - id: big-refund-to-human
    when: { action: refund, refund_above: 150 }
    route: hitl
    reason: "refund over auto-approve threshold"
  - id: low-confidence-to-human
    when: { confidence_below: 0.55 }
    route: hitl
    reason: "low confidence"
  - id: default-auto
    when: {}
    route: auto
    reason: "within policy — auto-resolved"
```

Conditions are `intent`, `action`, `refund_above`, `abuse_flag`, and
`confidence_below`. Tune the thresholds in `.env`
(`REFUND_AUTO_THRESHOLD_USD`, `ABUSE_RETURNS_FLAG_COUNT`,
`LOST_PARCEL_NO_SCAN_DAYS`) or load a per-tenant `PolicyVersion` to override
the defaults without code changes.

## Switching to live connectors

1. Set `CONNECTOR_MODE=live` in `.env`.
2. Fill the relevant placeholders:
   - `SHOPIFY_SHOP` (`your-store.myshopify.com`) + `SHOPIFY_ADMIN_TOKEN`
     (`shpat_...`)
   - `HELPDESK_PROVIDER` (`gorgias` | `zendesk`) + `HELPDESK_API_KEY`
   - `CARRIER_PROVIDER` (`easypost` | `shippo` | `aftership`) +
     `CARRIER_API_KEY`
3. Generate a real `FERNET_KEY`:
   ```
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```

For real intent classification, install the `llm` extra
(`pip install -e ".[llm]"`), set `USE_LLM=true`, and provide
`ANTHROPIC_API_KEY`. Each adapter and the classifier keep their mock
fallback while their own credential is still a placeholder, so a partial
rollout (e.g. live Shopify, mock carrier) works without code changes.

## Tests

```
make test                      # unit + integration
```

Integration tests spin up a throwaway `aftercare_test` Postgres database
(created if missing), reset to a clean schema each run, seed the synthetic
corpus, and assert the full pipeline resolves and routes correctly — including
that a HITL **approval actually executes** the proposed resolution and that the
abuse channel holds recall 1.0 with zero false flags and a positive separation
margin. They skip automatically if Postgres is unreachable.

## Design notes

- **Return abuse is a scored signal, not a counter.** The score blends absolute
  return volume with the return *rate* (returns ÷ orders), so it ranks rather
  than trips: a loyal high-volume customer clears while a low-order serial
  returner is caught — the case a raw `return_count >= N` line gets backwards.
  Routing flags on the score threshold, and the eval reports the **separation
  margin** between the weakest true abuser and the strongest legitimate customer,
  gating false flags at 0.
- **Every action is gated on the policy window *and* the abuse score.** Refunds,
  replacements, and carrier claims all check clause eligibility — measured from
  **delivery**, not order placement — before executing; a late damaged report or
  an out-of-window claim routes to a human instead of auto-acting.
- **HITL approval executes.** Approving a queued case runs the proposed
  resolution's adapter actions (refund / replacement / claim + reply) and marks
  the resolution human-actioned — approval is a real action, not a status flag.
  policy clauses to those whose `applies_to` actually matches the item class
  and reason, then fuses lexical + vector ranks (reciprocal-rank fusion,
  k=60) over that candidate set. Without the structured pre-filter a damaged
  case would get the order-status clause out-voted onto it; with it, the
  damaged case cites `§3.1` and an out-of-window return cites `§2.1` every
  time.
- **Deterministic mock embeddings.** Embeddings are SHA-1-bucketed and
  L2-normalized — *not* Python's `hash()`, which is `PYTHONHASHSEED`-
  randomized and would make retrieval non-reproducible across processes.
- **One corpus, two consumers.** `CASE_SPECS` in `synthetic/generator.py` is
  the single source of truth for the demo seed *and* the eval ground truth,
  so the showcase and the backtest can never silently disagree.
- **Fail safe to a human.** The policy engine routes anything it can't
  confidently auto-resolve — over-threshold refunds, escalations, low
  confidence, abuse flags, or no rule match — to the review queue rather than
  acting.
- **Audit is a hash chain, not just rows.** Each audit row hashes the
  previous row's hash plus its own content, so `verify_chain` detects any
  edit or deletion in history. This is the artifact a merchant's finance team
  actually checks.
- **Inline now, queue later.** The demo resolves cases inline for a
  zero-infrastructure run; the same `resolve_case` is the unit an RQ worker
  executes on the production async path.

## About this code

Companion demo to the vertical-agent work by
[acilox](https://github.com/acilox), part of the
[Acilox Agent Studio](../demo-studio). For paid implementation, hardening,
or extension of this pattern into your stack, open an issue.
