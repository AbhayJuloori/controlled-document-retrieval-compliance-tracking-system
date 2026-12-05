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
