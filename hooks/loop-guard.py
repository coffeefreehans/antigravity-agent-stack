"""Antigravity Stop Hook: Fast read-only guard for active Agentic Loops."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

PLUGIN_ROOT = Path(os.environ.get("PLUGIN_ROOT") or Path(__file__).resolve().parent.parent)


def main() -> None:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}

        if payload.get("continuationActive") or payload.get("terminationReason") != "NO_TOOL_CALL":
            print("{}")
            return

        conv_id = payload.get("conversationId") or ""
        if not conv_id:
            print("{}")
            return

        sys.path.insert(0, str(PLUGIN_ROOT))
        from memory_mcp.store import MemoryStore, default_db_path

        db_path = default_db_path()
        if not db_path.exists():
            print("{}")
            return

        store = MemoryStore(db_path, read_only=True)
        try:
            active = store.list_active_loops(conversation_id=conv_id)
        finally:
            store.close()

        if not active:
            print("{}")
            return

        lp = active[0]
        print(
            json.dumps(
                {
                    "decision": "continue",
                    "reason": (
                        f"Loop [{lp['loop_id']}] active ({lp['state']} {lp['current_step']}/{len(lp['steps'])}). "
                        "Verify & call loop_checkpoint(state='DONE'|'FAILED') before stopping."
                    ),
                },
                ensure_ascii=False,
                separators=(",", ":"),
            )
        )
    except Exception:
        print("{}")


if __name__ == "__main__":
    main()
