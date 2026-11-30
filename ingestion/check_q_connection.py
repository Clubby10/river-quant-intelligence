"""Check the tickerplant connection"""

import asyncio

from .q_writer import open_writer

async def main() -> None:
    async with open_writer() as writer:
        journal_count = await writer.journal_count()
        print(f"Connected to tickerplant. Active journal entries: {journal_count:,}")

if __name__ == "__main__":
    asyncio.run(main())
