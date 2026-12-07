"""Google Antigravity SDK Quickstart (Requirement 1 & 5 programmatic surface).

Requires: pip install google-antigravity and GEMINI_API_KEY (or Vertex / LiteRT local model).
Run inside Antigravity or standalone Python pipeline.
"""

from __future__ import annotations

import asyncio
import sys


async def main() -> None:
    try:
        from google.antigravity import Agent, CapabilitiesConfig, LocalAgentConfig
    except ImportError:
        print(
            "google-antigravity SDK is not installed in this Python environment.\n"
            "Install with: pip install google-antigravity\n"
            "Or run via Antigravity CLI: agy -p \"List files in workspace\""
        )
        return

    config = LocalAgentConfig(
        system_instructions="You are a concise engineering agent. Verify outputs before finishing.",
        capabilities=CapabilitiesConfig(),
    )

    async with Agent(config) as agent:
        response = await agent.chat("Check the current directory and summarize available modules.")
        async for token in response:
            sys.stdout.write(token)
            sys.stdout.flush()
        print()


if __name__ == "__main__":
    asyncio.run(main())
