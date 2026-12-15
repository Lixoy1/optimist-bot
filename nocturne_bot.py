#!/usr/bin/env python3
"""Standalone entrypoint. Uses NOCTURNE_BOT_TOKEN, never the main Optimist token."""
import asyncio

from nocturne.bot import main


if __name__ == "__main__":
    asyncio.run(main())
