"""One-time migration: add columns to threads and create message_feedback table."""
import asyncio
import asyncpg


async def main():
    conn = await asyncpg.connect("postgresql://rag:rag@localhost:5432/ragdb")
    try:
        # Add missing columns to threads (idempotent — skips if already exists)
        for stmt in [
            "ALTER TABLE threads ADD COLUMN IF NOT EXISTS summary TEXT",
            "ALTER TABLE threads ADD COLUMN IF NOT EXISTS summary_updated_at TIMESTAMPTZ",
            "ALTER TABLE threads ADD COLUMN IF NOT EXISTS message_count INTEGER NOT NULL DEFAULT 0",
        ]:
            await conn.execute(stmt)
            print(f"OK: {stmt}")

        # Create message_feedback table if it doesn't exist
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS message_feedback (
                id SERIAL PRIMARY KEY,
                message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                rating INTEGER NOT NULL,
                comment TEXT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                UNIQUE (message_id, user_id)
            )
        """)
        print("OK: message_feedback table ready")

    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
