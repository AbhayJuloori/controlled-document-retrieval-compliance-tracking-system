from __future__ import annotations

import asyncio
import importlib
import sys

import pytest

pytest.importorskip("mcp")


def test_mcp_server_registers_both_tools(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'mcp.db'}")
    sys.modules.pop("controlled_docs.mcp_server", None)
    server = importlib.import_module("controlled_docs.mcp_server")
    tools = {t.name: t for t in asyncio.run(server.mcp.list_tools())}
    assert set(tools) == {"search_documents", "get_document"}
    assert set(tools["search_documents"].inputSchema["required"]) == {"question", "role", "jurisdiction",
                                                                      "doc_type"}
    assert tools["get_document"].inputSchema["required"] == ["document_id", "role"]


def test_call_through_the_server_is_audited(tmp_path, monkeypatch):
    from sqlalchemy import select

    from controlled_docs.db import session_scope
    from controlled_docs.models import AuditLog

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'mcp.db'}")
    sys.modules.pop("controlled_docs.mcp_server", None)
    server = importlib.import_module("controlled_docs.mcp_server")
    asyncio.run(server.mcp.call_tool("get_document", {"document_id": "nope", "role": "Analyst"}))
    with session_scope(server.SESSIONS) as session:
        rows = list(session.scalars(select(AuditLog).where(AuditLog.action == "AGENT_TOOL_CALL")))
    assert [(r.details["tool"], r.details["outcome"]) for r in rows] == [
        ("get_document", "denied: not found or not readable")]
