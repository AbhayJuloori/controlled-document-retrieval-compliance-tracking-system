# Controlled Document Retrieval & Compliance Tracking System

A compliance-focused retrieval system for controlled documents with lifecycle awareness, jurisdiction filters, and audit-ready citations.

The project is designed around a practical problem: retrieving the right approved document version for the right user, at the right point in time, without losing traceability. Instead of treating document search as generic semantic search, it enforces document status, role-based access, jurisdiction, document type, and effective-date rules before returning a source-bounded answer.

## What the system does

- Ingests a document register workbook plus a local folder of controlled documents
- Normalizes metadata, versions, checksums, and document status
- Chunks and embeds content for retrieval
- Supports Postgres + `pgvector` in Docker and a SQLite JSON-vector fallback for local runs
- Enforces retrieval controls for `role`, `jurisdiction`, `doc_type`, and `as_of` date
- Defaults to `APPROVED` content only unless an authorized role requests broader access
- Logs ingestion, overrides, status transitions, and query activity to an append-only audit log
- Exposes both a CLI flow and a FastAPI service for citation-first Q&A

## Why this project matters

Many RAG demos show retrieval quality, but not governance. In regulated environments, the hard part is often not finding a relevant paragraph. It is proving that the returned answer came from the correct document version, that draft or obsolete content was excluded, and that the retrieval respected role and jurisdiction constraints. This project is built around that layer of control.

## Repository layout

```text
controlled-document-retrieval-compliance-tracking-system/
├── data/
│   ├── docs/
│   ├── document_register.xlsx
│   ├── generate_synthetic_data.py
│   └── qa_benchmark.jsonl
├── docs/
│   ├── architecture.md
│   └── sample_evaluation.md
├── scripts/
│   ├── ask.py
│   ├── compliance_tracker.py
│   ├── evaluate.py
│   ├── ingest.py
│   └── serve.py
├── src/controlled_docs/
├── tests/
├── .env.example
├── Dockerfile
├── Makefile
├── docker-compose.yml
└── pyproject.toml
```

## Core data model

- `documents`: document metadata, lifecycle status, and current-version pointer
- `document_versions`: effective dates, checksums, supersedence, and source paths
- `chunks`: chunk text, embeddings, and metadata JSON
- `access_policies`: role-based jurisdiction and document-type constraints
- `audit_log`: append-only history for ingestion, retrieval, and override events

`documents.current_version_id` is treated as the canonical current-version reference.

## Quick start

### Local SQLite fallback

```bash
cp .env.example .env
python3 -m venv .venv
. .venv/bin/activate
pip install ".[dev]"
python -m data.generate_synthetic_data
python -m scripts.ingest --register data/document_register.xlsx --docs-dir data/docs
python -m scripts.ask --role Analyst --jurisdiction US-FDA --doc-type SOP --as_of 2026-01-15 --question "Within how many business days must batch records be reviewed after manufacturing completion?"
python -m scripts.evaluate
python -m scripts.compliance_tracker --as_of 2026-01-15 --output artifacts/compliance_dashboard.csv
python -m scripts.serve
```

### Docker with Postgres + `pgvector`

```bash
cp .env.example .env
docker compose up --build
```

API: [http://localhost:8000](http://localhost:8000)

## Example query

```bash
python -m scripts.ask \
  --role Analyst \
  --jurisdiction US-FDA \
  --doc-type SOP \
  --as_of 2026-01-15 \
  --question "Within how many business days must batch records be reviewed after manufacturing completion?"
```

Sample output:

```text
Batch production records shall be reviewed within 1 business day after manufacturing completion. [DOC:cad3fe6d-986b-567b-b9fd-7093cc96ce31 VER:2 CH:87691cbb-33f5-5dc6-8590-36d86b628551]
Citations:
  - [DOC:cad3fe6d-986b-567b-b9fd-7093cc96ce31 VER:2 CH:87691cbb-33f5-5dc6-8590-36d86b628551]
```

## API example

```bash
curl -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{
    "role": "Analyst",
    "jurisdiction": "US-FDA",
    "doc_type": "SOP",
    "as_of": "2026-01-15",
    "question": "Within how many business days must batch records be reviewed after manufacturing completion?"
  }'
```

## MCP tool server for agents

`src/controlled_docs/mcp_server.py` exposes the same controls to agents over MCP (stdio):

| Tool | Arguments | Returns |
|---|---|---|
| `search_documents` | `question`, `role`, `jurisdiction`, `doc_type`, optional `as_of` (YYYY-MM-DD, default today), `top_k`, `include_nonapproved` | passages from the version in force on `as_of`, each with title, version, effective date, score and a `[DOC:… VER:… CH:…]` citation |
| `get_document` | `document_id`, `role`, optional `version` or `as_of` (default today) | register entry, version history with supersedence, and the passages of the chosen version with `[DOC:… VER:… CH:…]` citations |

Role, jurisdiction, document-type and APPROVED-only rules are the same as the API. Every call, allowed,
denied or failed (for example a malformed date), is appended to `audit_log` as an `AGENT_TOOL_CALL` event
with its arguments and outcome; `tests/test_agent_tools.py` checks each case. Unknown and restricted
document ids get the same error, so an agent cannot probe which ids exist.

Like the `/ask` API, the server trusts the `role` the caller passes; it has no authentication of its own.
Run it only behind a client or gateway that sets the role from a verified identity.

```bash
pip install -e ".[mcp]"                      # Python 3.10+
make sample-data ingest                      # or point DATABASE_URL at your database
claude mcp add controlled-docs -- .venv/bin/python -m controlled_docs.mcp_server
```

For Claude Desktop, add the same command under `mcpServers` in `claude_desktop_config.json`.

`tests/test_mcp_server.py` checks that both tools register with FastMCP and that a call through the server
writes its audit row.

## Evaluation and outputs

The synthetic benchmark includes 60 questions across `US-FDA`, `EU-MDR`, and `ISO13485`, spanning `SOP`, `WI`, `POLICY`, `TRAINING`, and `CAPA`.

Run:

```bash
python -m scripts.evaluate
```

Outputs:

- `artifacts/evaluation_report.csv`
- `artifacts/evaluation_summary.md`
- `benchmarks/evaluation.json`

Metrics: recall@k of the expected document version, citation accuracy (any citation names the
expected document and version), top citation accuracy (the first citation does), stale version
citation rate (an answer cites another version of the expected document) and sentence grounding.
On the synthetic set: 60 questions, recall 1.00, citation accuracy 1.00, top citation 1.00, stale
version citations 0.00, grounding 0.588. The questions are written from the documents, so treat
these as a regression floor, not a retrieval quality claim.

`python -m scripts.evaluate --check` exits 1 if any metric moves more than 0.02 the wrong way from
`benchmarks/eval_baseline.json`, or if the question count changes. CI builds the sample data, ingests
it and runs the check on every push and pull request.

You can also generate a compliance dashboard export with:

```bash
python -m scripts.compliance_tracker --as_of 2026-01-15 --output artifacts/compliance_dashboard.csv
```

Flags include:

- `REAPPROVAL_OVERDUE`
- `DRAFT_IN_CONTROLLED_SET`
- `OBSOLETE_ACTIVE_REFERENCE`
- `NO_EFFECTIVE_VERSION`

## Environment variables

- `DATABASE_URL`: SQLite by default, or Postgres for `pgvector`
- `EMBEDDING_BACKEND`: `local` or `openai`
- `OPENAI_API_KEY`: required only for OpenAI embeddings
- `OPENAI_EMBEDDING_MODEL`: default `text-embedding-3-small`
- `CHUNK_SIZE`, `CHUNK_OVERLAP`, `RETRIEVAL_TOP_K`, `REVIEW_WINDOW_DAYS`

## Security notes

- The repository uses synthetic data only
- `.env` files and API keys should not be committed
- Audit logs intentionally capture filters and object IDs, so prompts should not contain secrets
- OpenAI embeddings are optional and disabled by default

## Notes

- The retrieval flow is citation-first and source-bounded
- The local fallback uses a hashing vectorizer so the system works without paid API keys
- The synthetic corpus intentionally includes conflicting jurisdictions, version drift, draft content, and obsolete references to exercise the control layer
