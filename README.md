# Autonomous IT / ERP Incident Triage Agent

A small portfolio project that investigates ERP incidents using PostgreSQL evidence, a separate HTTP logs service, and local business rules. The agent correlates those sources, proposes a restricted change when evidence is strong, pauses for a human decision, executes only the approved stored plan, verifies the result, and records an audit trail.

## Start with Docker

1. Copy `.env.example` to `.env`.
2. Run `docker compose up --build`.
3. In another terminal, run `docker compose exec api python -m scripts.seed`.
4. Open [http://localhost:8000](http://localhost:8000) for the incident dashboard or [http://localhost:8000/docs](http://localhost:8000/docs) for Swagger.

Docker Compose starts PostgreSQL, the API, and the mock billing logs service. The services share the database; the log service exposes records over HTTP and the agent calls it as a separate service. The API creates tables and initializes the LangGraph PostgreSQL checkpoint tables on startup. The seed command inserts the five reproducible demo orders and their customer records.

For local Python development, use Python 3.12, install `requirements.txt`, copy `.env.example` to `.env`, and set `DATABASE_URL`, `CHECKPOINT_DATABASE_URL`, and `LOG_SERVICE_URL` for your local services. Run `python -m scripts.seed`, then `uvicorn app.main:app --reload` and `uvicorn mock_services.log_service.main:app --port 8001` in separate terminals.

## Demonstration workflow

Create an incident:

```json
POST /incidents
{
  "title": "Billing sync failed",
  "description": "Order #4092 failed to synchronize with billing",
  "order_id": 4092
}
```

Start the investigation with `POST /incidents/{id}/investigations`. For order 4092, the response includes the database record, log result, matching business rules, root cause, confidence, and a proposed plan. The incident moves to `AWAITING_APPROVAL` and no order data is changed. Review the proposal, then send:

```json
POST /incidents/{id}/approval
{
  "plan_id": 1,
  "version": 1,
  "approved": true,
  "approver": "operator@example.com"
}
```

Set `approved` to `false` to reject it. Approval resumes the same persisted LangGraph thread. The remediation service checks the plan id, version, status, exact stored payload, and order id before starting a transaction. It applies the customer-verified tax code and retries billing together. Verification checks the order tax code, successful sync status, and synchronized billing record before setting `RESOLVED`.

Useful endpoints:

| Method | Path | Purpose |
|---|---|---|
| POST | `/incidents` | Create an incident |
| GET | `/incidents` | List incidents |
| GET | `/incidents/{id}` | Incident with history and plans |
| POST | `/incidents/{id}/investigations` | Start investigation |
| POST | `/incidents/{id}/approval` | Approve or reject a pending plan |
| GET | `/incidents/{id}/history` | Read investigation and workflow history |
| GET | `/incidents/{id}/remediation` | List plans for an incident |
| GET | `/remediation/{plan_id}` | Inspect one plan |
| GET | `/logs/order/{order_id}` | Mock logs service (port 8001) |
| GET | `/health` | API liveness check |

## Architecture

`app/main.py` provides the API and lightweight dashboard. SQLAlchemy models are in `app/models.py`; `app/database.py` creates request sessions. `app/agent.py` defines the LangGraph workflow and its typed state. It investigates the order, calls the independent logs service over HTTP, retrieves matching Markdown paragraphs, and correlates known evidence deterministically. Groq configuration is available for future language generation, but the current root cause and remediation decision deliberately do not depend on an LLM; database facts and allowed business rules remain the authority.

The graph uses a PostgreSQL LangGraph checkpointer and a stable `incident-{id}` thread id. The `human_approval` node uses `interrupt()`. An approval resumes that thread with the operator identity and stored plan reference. A rejection also resumes the thread so the workflow and incident status reach a terminal state. Unsafe or weakly supported cases end in `NEEDS_MANUAL_REVIEW` and do not create an executable plan.

## Safety model

- Investigation reads only the specific order, customer, and billing records needed; it does not expose arbitrary SQL to the model.
- Executable operations are allowlisted in `app/remediation.py`; values and target record are checked in Python and updates use SQLAlchemy parameters inside a transaction.
- The executor locks and consumes an approved plan once, and compares the full stored plan with the requested plan before mutation.
- A rejected, expired, stale, or unapproved plan cannot execute. Expired proposals move the incident to manual investigation.
- Audit events capture approval/rejection and successful execution. Investigation history captures evidence outcomes and verification.
- The demo's API accepts an approver name but has no authentication layer; deploy behind an authenticated identity provider before using it outside a local demo.

## Seed scenarios

| Order | Scenario | Expected behavior |
|---|---|---|
| 4092 | Missing tax code; matching billing error and customer configuration | Strong cause; approval-gated fix and billing retry |
| 4093 | Customer reference points to missing customer 999 | Evidence is inconsistent; manual review |
| 4094 | Billing timeout with otherwise valid order | No automatic retry proposal yet; manual review |
| 4095 | Cancelled order rejected by billing | No remediation; manual review |
| 4096 | Missing tax code in request payload | Log says payload field missing, not confirmed billing validation; manual review |

Seeded application logs are served by the mock service. The knowledge base is under `app/knowledge_base/`. Retrieval scores paragraphs by overlap with incident terms; it is intentionally small and transparent rather than using an external vector store.

## Database tables

`incidents`, `orders`, `customers`, `billing_records`, `application_logs`, `investigation_history`, `remediation_plans`, and `audit_logs`. The customer reference on orders is intentionally not a database foreign key so the seed data can represent an upstream orphaned ERP reference for investigation.

## Configuration

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | SQLAlchemy PostgreSQL connection |
| `CHECKPOINT_DATABASE_URL` | LangGraph checkpoint connection |
| `LOG_SERVICE_URL` | Base URL for the mock logs API |
| `APPROVAL_TTL_MINUTES` | Proposal validity window |
| `GROQ_API_KEY` | Optional LLM key; not required by deterministic analysis |
| `GROQ_MODEL` | Configured Groq model name |

Compose credentials are demo-only. Do not commit `.env` or use these credentials in a deployed environment.

## Tests

Run `pytest -q`. The unit tests use an in-memory SQLite database for evidence retrieval and remediation safety, so they do not require a live Groq key or PostgreSQL service. Full API/checkpointer integration testing requires Docker services to be running.

## Resume description

Built a FastAPI and PostgreSQL ERP incident triage system with a durable LangGraph human approval interrupt, evidence-grounded investigation across database records, an HTTP log service, and local business rules. Implemented allowlisted transactional remediation, plan-bound approval, audit history, post-fix verification, a demo dashboard, and reproducible Docker scenarios.

## Interview walkthrough

1. Explain why deterministic evidence correlation decides whether a remediation can be proposed, while an LLM cannot invent database values or SQL.
2. Show the persistent LangGraph thread and the `interrupt()` / `Command(resume=...)` approval cycle.
3. Walk through the plan payload check, row locks, transaction, and duplicate execution prevention in the remediation service.
4. Explain why resolution requires three post-change facts: the tax code is correct, synchronization succeeded, and a billing record is synchronized.
5. Describe how the 4093–4096 seeds exercise uncertainty and refusal paths.

Potential questions: How would you authenticate approvers? How would you version/migrate production schemas? How should transient billing retries be idempotent? How would you add observability and per-tool timeouts? What evidence threshold should permit an automated proposal?
