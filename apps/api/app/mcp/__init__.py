"""makhzan's public, read-only MCP server (docs/mcp.md).

Five tools over the same router code the website's API runs, so every
`listed` / `is_public()` / `is_shown()` filter applies here exactly as there.
Served by its own process (`uvicorn app.mcp.main:app`), never under `/api`.
"""
