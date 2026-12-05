"""MCP server (stdio) exposing version-aware document search to agents.

    pip install -e ".[mcp]"
    python -m controlled_docs.mcp_server          # uses DATABASE_URL etc. from .env, like the API

Each tool call opens its own session and commits its audit event.
"""


from typing import Any

from mcp.server.fastmcp import FastMCP

from controlled_docs import agent_tools
from controlled_docs.config import AppConfig
from controlled_docs.db import initialize_database, session_scope
from controlled_docs.embeddings import get_embedder

CONFIG = AppConfig.from_env()
SESSIONS = initialize_database(CONFIG)
EMBEDDER = get_embedder(CONFIG)

mcp = FastMCP("controlled-documents")


@mcp.tool()
def search_documents(question: str, role: str, jurisdiction: str, doc_type: str, as_of: str | None = None,
                     top_k: int = 5, include_nonapproved: bool = False) -> dict[str, Any]:
    """Search controlled documents in force on `as_of` (YYYY-MM-DD, default today) that `role` may read.

    Returns passages with citations [DOC:<id> VER:<n> CH:<chunk>]. Only APPROVED versions unless an Auditor
    sets include_nonapproved. Every call is written to the audit log."""
    with session_scope(SESSIONS) as session:
        return agent_tools.search_documents(
            session, CONFIG, EMBEDDER, question=question, role=role, jurisdiction=jurisdiction,
            doc_type=doc_type, as_of=as_of, top_k=top_k, include_nonapproved=include_nonapproved)


@mcp.tool()
def get_document(document_id: str, role: str, as_of: str | None = None, version: int | None = None) -> dict[str, Any]:
    """Register entry, version history and cited passages of one version of a document: `version` if given,
    else the version in force on `as_of` (YYYY-MM-DD, default today)."""
    with session_scope(SESSIONS) as session:
        return agent_tools.get_document(session, document_id=document_id, role=role, as_of=as_of,
                                        version=version)


if __name__ == "__main__":
    mcp.run()
