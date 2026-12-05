from __future__ import annotations

from datetime import date

from sqlalchemy import select

from controlled_docs.agent_tools import NOT_READABLE, get_document, search_documents
from controlled_docs.config import AppConfig
from controlled_docs.embeddings import get_embedder
from controlled_docs.models import AuditLog, Document, DocumentStatus

QUESTION = "Within how many business days must batch records be reviewed after manufacturing completion?"


def tool_events(session):
    return list(session.scalars(select(AuditLog).where(AuditLog.action == "AGENT_TOOL_CALL")))


def test_search_returns_cited_passages_for_the_version_in_force(populated_session, app_config: AppConfig):
    emb = get_embedder(app_config)
    old = search_documents(populated_session, app_config, emb, question=QUESTION, role="Analyst",
                           jurisdiction="US-FDA", doc_type="SOP", as_of="2024-06-30")
    new = search_documents(populated_session, app_config, emb, question=QUESTION, role="Analyst",
                           jurisdiction="US-FDA", doc_type="SOP", as_of="2026-01-15")
    assert old["results"] and new["results"]
    assert any("VER:1" in r["citation"] for r in old["results"])
    assert any("VER:2" in r["citation"] for r in new["results"])
    assert set(new["results"][0]) == {"document_id", "title", "version", "effective_date", "citation",
                                      "snippet", "score"}
    events = tool_events(populated_session)
    assert len(events) == 2 and all(e.details["outcome"].startswith("ok") for e in events)
    assert events[0].details["tool"] == "search_documents" and events[0].actor == "Analyst"


def test_denied_search_is_refused_and_audited(populated_session, app_config: AppConfig):
    out = search_documents(populated_session, app_config, get_embedder(app_config), question=QUESTION,
                           role="Analyst", jurisdiction="US-FDA", doc_type="SOP", include_nonapproved=True)
    assert out["results"] == [] and "Auditor" in out["error"]
    (event,) = tool_events(populated_session)
    assert event.details["outcome"].startswith("denied")


def test_get_document_history_and_access(populated_session):
    approved = populated_session.scalars(
        select(Document).where(Document.status == DocumentStatus.APPROVED)).first()
    out = get_document(populated_session, document_id=str(approved.document_id), role="Auditor")
    assert out["document_id"] == str(approved.document_id) and out["versions"]
    assert out["selected_version"] == max(v["version"] for v in out["versions"]
                                          if v["effective_date"] <= str(date.today()))
    assert out["passages"] and all(p["citation"].startswith(f"[DOC:{approved.document_id} VER:")
                                   for p in out["passages"])

    draft = populated_session.scalars(
        select(Document).where(Document.status != DocumentStatus.APPROVED)).first()
    if draft is not None:  # non-approved documents are for auditors only
        restricted = get_document(populated_session, document_id=str(draft.document_id), role="Analyst")
        assert restricted == {"error": NOT_READABLE}
    # unknown ids get the same answer as restricted ones, so ids cannot be probed
    assert get_document(populated_session, document_id="not-a-uuid", role="Auditor") == {"error": NOT_READABLE}
    outcomes = [e.details["outcome"] for e in tool_events(populated_session)]
    assert outcomes[0] == "ok" and all(o.startswith("denied") for o in outcomes[1:])


def test_get_document_selects_an_explicit_version(populated_session):
    doc = next(d for d in populated_session.scalars(select(Document)) if len(d.versions) > 1)
    first = min(v.version_number for v in doc.versions)
    out = get_document(populated_session, document_id=str(doc.document_id), role="Auditor", version=first)
    assert out["selected_version"] == first and out["selected_by"] == "version"
    assert all(f"VER:{first} " in p["citation"] for p in out["passages"])


def test_bad_input_is_still_audited(populated_session, app_config: AppConfig):
    doc = populated_session.scalars(select(Document).where(Document.status == DocumentStatus.APPROVED)).first()
    out = get_document(populated_session, document_id=str(doc.document_id), role="Auditor", as_of="31/31/2024")
    assert "error" in out
    out = search_documents(populated_session, app_config, get_embedder(app_config), question=QUESTION,
                           role="Analyst", jurisdiction="US-FDA", doc_type="SOP", as_of="not-a-date")
    assert out["results"] == [] and "error" in out
    outcomes = [(e.details["tool"], e.details["outcome"]) for e in tool_events(populated_session)]
    assert [t for t, _ in outcomes] == ["get_document", "search_documents"]
    assert all(o.startswith("error:") for _, o in outcomes)
