"""Tool functions for agents: version-aware search and document lookup with structured JSON results.

They reuse RetrievalService and the access policies, and every call (allowed or denied) is written to the
append-only audit log as an AGENT_TOOL_CALL event. mcp_server.py exposes them over MCP; tests call them
directly.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from sqlalchemy.orm import Session, joinedload

from controlled_docs.audit import log_event
from controlled_docs.config import AppConfig
from controlled_docs.embeddings import Embedder
from controlled_docs.models import AccessPolicy, Document, DocumentStatus
from controlled_docs.retrieval import RetrievalQuery, RetrievalService
from controlled_docs.utils import parse_date


def _audit(session: Session, role: str, tool: str, args: dict[str, Any], outcome: str) -> None:
    log_event(session, actor=role, action="AGENT_TOOL_CALL", object_type="agent_tool", object_id=tool,
              details={"tool": tool, "args": args, "outcome": outcome})


NOT_READABLE = "Document not found or not readable by this role"


def search_documents(session: Session, config: AppConfig, embedder: Embedder, *, question: str, role: str,
                     jurisdiction: str, doc_type: str, as_of: str | None = None, top_k: int = 5,
                     include_nonapproved: bool = False) -> dict[str, Any]:
    """Passages from the document versions in force on `as_of` (default today) that `role` may read."""
    args = {"question": question, "jurisdiction": jurisdiction, "doc_type": doc_type,
            "as_of": as_of, "top_k": top_k, "include_nonapproved": include_nonapproved}
    try:
        return _search(session, config, embedder, args, role)
    except Exception as err:  # bad dates, database errors: still one audit row per call
        _audit(session, role, "search_documents", args, f"error: {type(err).__name__}: {err}")
        return {"error": f"{type(err).__name__}: {err}", "results": []}


def _search(session, config, embedder, args, role):
    question, jurisdiction, doc_type = args["question"], args["jurisdiction"], args["doc_type"]
    top_k, include_nonapproved = args["top_k"], args["include_nonapproved"]
    as_of_date = parse_date(args["as_of"]) if args["as_of"] else date.today()
    try:
        results = RetrievalService(session, config, embedder).retrieve(RetrievalQuery(
            role=role, jurisdiction=jurisdiction, doc_type=doc_type, as_of_date=as_of_date,
            question=question, top_k=top_k, include_nonapproved=include_nonapproved))
    except PermissionError as err:
        _audit(session, role, "search_documents", args, f"denied: {err}")
        return {"error": str(err), "results": []}
    _audit(session, role, "search_documents", args, f"ok: {len(results)} results")
    return {
        "as_of": str(as_of_date),
        "results": [{"document_id": r.document_id, "title": r.title, "version": r.version_number,
                     "effective_date": r.effective_date, "citation": r.citation, "snippet": r.snippet,
                     "score": r.score} for r in results],
    }


def get_document(session: Session, *, document_id: str, role: str, as_of: str | None = None,
                 version: int | None = None) -> dict[str, Any]:
    """Register entry, version history, and the passages (with citations) of one version: `version` if given,
    else the version in force on `as_of` (default today)."""
    args = {"document_id": document_id, "as_of": as_of, "version": version}
    try:
        return _get_document(session, args, role)
    except Exception as err:
        _audit(session, role, "get_document", args, f"error: {type(err).__name__}: {err}")
        return {"error": f"{type(err).__name__}: {err}"}


def _get_document(session, args, role):
    document_id, as_of, version = args["document_id"], args["as_of"], args["version"]
    policy = session.get(AccessPolicy, role)
    try:
        doc = session.get(Document, uuid.UUID(document_id), options=[joinedload(Document.versions)])
    except ValueError:
        doc = None
    readable = (policy is not None and doc is not None and doc.jurisdiction in policy.allowed_jurisdictions
                and doc.doc_type in policy.allowed_doc_types
                and (doc.status == DocumentStatus.APPROVED or role == "Auditor"))
    if not readable:  # one message for unknown and restricted ids, so ids cannot be probed
        _audit(session, role, "get_document", args, "denied: not found or not readable")
        return {"error": NOT_READABLE}
    as_of_date = parse_date(as_of) if as_of else date.today()
    versions = sorted(doc.versions, key=lambda v: (v.effective_date, v.version_number))
    if version is not None:
        chosen = next((v for v in versions if v.version_number == version), None)
    else:
        in_force = [v for v in versions if v.effective_date <= as_of_date]
        chosen = in_force[-1] if in_force else None
    passages = [] if chosen is None else [
        {"citation": f"[DOC:{doc.document_id} VER:{chosen.version_number} CH:{c.chunk_id}]", "text": c.text}
        for c in sorted(chosen.chunks, key=lambda c: c.chunk_index)]
    _audit(session, role, "get_document", args, "ok")
    return {
        "document_id": str(doc.document_id), "title": doc.title, "doc_type": doc.doc_type,
        "jurisdiction": doc.jurisdiction, "owner": doc.owner, "status": doc.status.value,
        "versions": [{"version": v.version_number, "effective_date": str(v.effective_date),
                      "supersedes": str(v.supersedes_version_id) if v.supersedes_version_id else None}
                     for v in versions],
        "selected_version": chosen.version_number if chosen else None,
        "selected_by": "version" if version is not None else f"in force on {as_of_date}",
        "passages": passages,
    }
