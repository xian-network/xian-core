"""BDS batch commits must write every queued query exactly once, in block order.

finalize_block() schedules `bds.commit_batch()` with asyncio.create_task() and does not
await it. While a node syncs, the next block arrives before the previous commit has
finished, so several commits overlap. They used to iterate the same shared list (writing
each query once per overlapping commit) and reset it when done (dropping queries queued
in between).
"""
import asyncio
import unittest

from xian.services.bds.database import DB


class _Context:
    def __init__(self, value=None):
        self.value = value

    async def __aenter__(self):
        return self.value

    async def __aexit__(self, *exc):
        return False


class FakeConnection:
    def __init__(self, log):
        self.log = log

    async def execute(self, query, *params):
        await asyncio.sleep(0)  # a real execute yields while waiting on Postgres
        self.log.append((query, params))

    def transaction(self):
        return _Context()


class FakePool:
    def __init__(self):
        self.log = []
        self.acquired = 0

    def acquire(self):
        self.acquired += 1
        return _Context(FakeConnection(self.log))


def make_db():
    db = DB(config=None)
    db.pool = FakePool()
    return db


class TestBdsBatchCommits(unittest.IsolatedAsyncioTestCase):

    async def test_overlapping_commits_write_each_query_once_in_order(self):
        db = make_db()
        expected, commits = [], []

        for block in range(5):
            for i in range(3):
                db.add_query_to_batch(f"INSERT block {block} row {i}", [block, i])
                expected.append((f"INSERT block {block} row {i}", (block, i)))
            # Like finalize_block: schedule the commit and move on to the next block
            commits.append(asyncio.create_task(db.commit_batch_to_disk()))
            await asyncio.sleep(0)  # the commit starts before the next block arrives

        await asyncio.gather(*commits)
        self.assertEqual(db.pool.log, expected)

    async def test_queries_queued_during_a_commit_go_to_the_next_commit(self):
        db = make_db()
        db.add_query_to_batch("INSERT a", [])
        first = asyncio.create_task(db.commit_batch_to_disk())
        await asyncio.sleep(0)

        db.add_query_to_batch("INSERT b", [])
        self.assertEqual(db.batch, [("INSERT b", [])])
        await first
        self.assertEqual(db.pool.log, [("INSERT a", ())])

        await db.commit_batch_to_disk()
        self.assertEqual(db.pool.log, [("INSERT a", ()), ("INSERT b", ())])

    async def test_empty_batch_does_not_touch_the_database(self):
        db = make_db()
        await db.commit_batch_to_disk()
        self.assertEqual(db.pool.acquired, 0)

    def test_batches_are_not_shared_between_instances(self):
        a, b = make_db(), make_db()
        a.add_query_to_batch("INSERT a", [])
        self.assertEqual(b.batch, [])


if __name__ == "__main__":
    unittest.main()
