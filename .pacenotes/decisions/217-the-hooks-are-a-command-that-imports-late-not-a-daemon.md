---
issue: 217
date: 2026-12-23
paths: ["plugin/src/pacenotes/status_block.py", "plugin/hooks/hooks.json"]
---
# The hooks are a command that imports late, not a daemon

**Why**: Claude Code waits for the hooks at each turn. Most of their time went to imports the answer does not need: importing late brings it close to what `uv run` alone costs, with nothing left running.

**Ruled out**: A daemon answering over MCP: Claude Code skips `mcp_tool` hooks when a session starts, so the command would stay, next to one more process per session.
