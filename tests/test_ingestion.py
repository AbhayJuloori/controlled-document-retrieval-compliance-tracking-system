from __future__ import annotations

from sqlalchemy import func, select

from controlled_docs.models import AuditLog, Chunk, Document, DocumentVersion


def test_ingestion_persists_documents_versions_and_chunks(populated_session) -> None:
    document_count = populated_session.scalar(select(func.count()).select_from(Document))
    version_count = populated_session.scalar(select(func.count()).select_from(DocumentVersion))
    chunk_count = populated_session.scalar(select(func.count()).select_from(Chunk))
    audit_count = populated_session.scalar(select(func.count()).select_from(AuditLog))

    # data/document_register.xlsx: 11 approved documents with 2 versions, 1 draft and 1 obsolete document
    assert document_count == 13
    assert version_count == 24
    assert chunk_count > 22
    assert audit_count >= version_count
