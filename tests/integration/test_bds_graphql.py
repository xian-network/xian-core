"""Exercise the BDS schema on the disposable xian database used by CI."""
import os
import unittest

import asyncpg

from xian.services.bds import sql


@unittest.skipUnless(os.getenv("DATABASE_URL"), "requires a test PostgreSQL database")
class TestBdsGraphQL(unittest.IsolatedAsyncioTestCase):
    async def test_event_indexes_and_readonly_role(self):
        conn = await asyncpg.connect(os.environ["DATABASE_URL"])
        self.addAsyncCleanup(conn.close)
        transaction = conn.transaction()
        await transaction.start()

        async def rollback():
            await transaction.rollback()

        self.addAsyncCleanup(rollback)

        await conn.execute(sql.create_transactions())
        await conn.execute(sql.create_readonly_role())
        await conn.execute(sql.create_events())
        # Simulate a previous install with excessive direct grants.
        await conn.execute("GRANT UPDATE ON events TO readonly_user")
        await conn.execute("GRANT USAGE ON events_id_seq TO readonly_user")
        await conn.execute(sql.create_readonly_role())
        await conn.execute(sql.create_events())
        await conn.execute("CREATE TABLE bds_future_table (id integer)")

        indexes = await conn.fetch(
            "SELECT indexdef FROM pg_indexes "
            "WHERE schemaname = 'public' AND tablename = 'events'"
        )
        definitions = {row["indexdef"].split(" USING ")[1] for row in indexes}
        self.assertIn("btree (contract, event, id)", definitions)
        self.assertIn("btree (contract, event, created DESC)", definitions)

        settings = await conn.fetchval(
            "SELECT rolconfig FROM pg_roles WHERE rolname = 'readonly_user'"
        )
        self.assertIn("default_transaction_read_only=on", settings)
        self.assertIn("statement_timeout=1s", settings)
        await conn.execute("SET LOCAL ROLE readonly_user")
        for table in ("transactions", "events", "bds_future_table"):
            self.assertTrue(await conn.fetchval(
                "SELECT has_table_privilege($1::text, 'SELECT')", table
            ))
            self.assertFalse(await conn.fetchval(
                "SELECT has_table_privilege($1::text, 'INSERT,UPDATE,DELETE,TRUNCATE')",
                table,
            ))
        self.assertFalse(await conn.fetchval(
            "SELECT has_sequence_privilege('events_id_seq', 'USAGE,UPDATE')"
        ))
