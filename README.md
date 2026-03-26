# SAP O2C Context Graph + Conversational Query System

This project implements the Forward Deployed Engineer assignment: build a graph-driven exploration and conversational analytics system over the SAP Order-to-Cash dataset.

## What Is Implemented

- Graph construction from JSONL dataset into normalized SQLite + NetworkX graph.
- Interactive graph visualization (expand nodes, inspect metadata, relationship browsing).
- Conversational query interface (natural language -> SQL -> grounded answer).
- Assignment-aligned query support for:
  - products with highest billing-document coverage
  - billing document flow trace (Sales Order -> Delivery -> Billing -> Journal Entry)
  - broken/incomplete sales order flows
- Guardrails that reject off-topic prompts.

## Architecture

### 1. Data Layer

- Source: `sap-o2c-data/*/*.jsonl`
- Ingestion: `backend/ingest.py`
- Storage: `o2c.db` (SQLite)

Why SQLite:
- Fast local setup and zero external dependencies.
- Works well for relational joins needed by O2C flow tracing.
- Easy to inspect/debug during iteration.

### 2. Graph Layer

- Graph builder: `backend/graph_builder.py`
- Graph type: directed graph (`networkx.DiGraph`)
- Node types: Customer, Product, Plant, SalesOrder, Delivery, Billing, Payment, Address
- Edge examples:
  - SalesOrder -> Customer (`SOLD_TO`)
  - SalesOrder -> Product (`CONTAINS_PRODUCT`)
  - Delivery -> SalesOrder (`FULFILLS`)
  - Billing -> Delivery (`INVOICES`)
  - Payment -> Billing (`SETTLES` when journal link exists)

### 3. API Layer

- Server: FastAPI (`backend/main.py`)
- Key endpoints:
  - `GET /api/graph/stats`
  - `GET /api/graph/overview`
  - `GET /api/graph/node/{id}`
  - `GET /api/graph/expand/{id}`
  - `POST /api/graph/search`
  - `POST /api/query`
  - `GET /api/query/examples`

### 4. UI Layer

- Static frontend: `frontend/index.html`, `frontend/styles.css`, `frontend/app.js`
- Graph rendering: Cytoscape.js
- Features:
  - node click -> metadata and relationship inspector
  - node right-click -> graph expansion
  - search and quick-focus
  - chat panel with example prompts

## LLM Prompting Strategy

Implemented in `backend/llm_query.py`.

- System prompt includes full schema and relationship hints.
- LLM output is constrained to strict JSON format:
  - `is_relevant`
  - `sql`
  - `explanation`
- SQL safety validation ensures SELECT-only behavior.
- Query execution uses SQLite and returns data-backed responses.

### Reliability Enhancements

- Deterministic templates for core assignment queries.
- Robust JSON extraction from model responses (handles markdown wrappers).
- One-pass SQL self-correction on execution failure.
- Fallback non-LLM formatter for deterministic output when needed.

## Guardrails

Guardrails are implemented in two stages:

1. Pre-LLM topical filter: reject clearly off-topic prompts.
2. LLM-level relevance gate: if `is_relevant=false`, return domain restriction message.

Example guardrail response:

> This system is designed to answer questions related to the SAP Order-to-Cash dataset only...

## Setup

### 1) Install dependencies

```bash
pip install -r requirements.txt
```

### 2) Configure environment

Create `.env` from `.env.example` and set:

```env
GEMINI_API_KEY=your_key_here
```

Note:
- Core assignment example questions still work using deterministic templates even without an API key.
- Dynamic NL-to-SQL for arbitrary in-domain questions requires `GEMINI_API_KEY`.

### 3) Run

```bash
uvicorn backend.main:app --reload
```

Open:
- App: `http://127.0.0.1:8000/`
- API docs: `http://127.0.0.1:8000/docs`

### Deploy on Vercel

- Keep `app.py` at repository root as the FastAPI entrypoint.
- In Vercel Project Settings:
  - Framework Preset: `Other`
  - Root Directory: repository root
  - Build Command: leave empty
  - Output Directory: leave empty
- Add environment variable:
  - `GEMINI_API_KEY` (optional for dynamic NL->SQL; template queries still work without it)

## Project Structure

- `backend/ingest.py` - JSONL to SQLite ingestion pipeline
- `backend/graph_builder.py` - graph construction and traversal helpers
- `backend/llm_query.py` - NL query processing, SQL generation, and guardrails
- `backend/main.py` - FastAPI endpoints and app wiring
- `frontend/` - graph + chat interface
- `sap-o2c-data/` - provided dataset

## Quick Demo Script

1. Open graph overview and click a Billing node.
2. Right-click a node to expand neighbors.
3. Ask in chat:
   - "Which products are associated with the highest number of billing documents?"
   - "Trace the full flow of billing document 90000000"
   - "Identify sales orders that have broken or incomplete flows"
4. Ask an off-topic question (e.g., "Write a poem") to show guardrails.

## Screenshots

### Graph Overview

![Graph Overview](assets/screenshots/01-overview.png)

### Node Inspector

![Node Inspector](assets/screenshots/02-node-inspector.png)

### Conversational Query

![Conversational Query](assets/screenshots/03-chat-query.png)

## Submission Checklist Alignment

- Working app + API: implemented.
- Public repo: ready for push.
- README with architecture, DB choices, prompting, guardrails: included.
- AI session logs: include exported transcript from Copilot/other tools as requested.

## Known Limitations / Next Improvements

- Graph expansion currently uses 1-hop neighborhood; deeper path traversal could be added.
- Query intent classification is lightweight and can be expanded with semantic routing.
- Optional bonus: highlight entities referenced in chat answers directly on graph.
