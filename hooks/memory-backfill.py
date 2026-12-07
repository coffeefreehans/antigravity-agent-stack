"""Antigravity SessionStart Hook: Cross-session Persistent Memory Backfill."""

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
        workspace_paths = payload.get("workspacePaths") or []

        sys.path.insert(0, str(PLUGIN_ROOT))
        from memory_mcp.store import MemoryStore, default_db_path

        db_path = default_db_path()
        if not db_path.exists():
            print("{}")
            return

        store = MemoryStore(db_path)
        summary = store.build_backfill_summary(workspace_paths=workspace_paths, limit=8)
        if not summary:
            print("{}")
            return

        print(
            json.dumps(
                {"injectSteps": [{"systemMessage": {"systemMessage": summary}}]},
                ensure_ascii=False,
            )
        )
    except Exception:
        print("{}")


if __name__ == "__main__":
    main()
