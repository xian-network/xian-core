"""The contracting driver cache must expire by block time, not wall-clock time.

The driver keeps written values in a TTLCache (6 h). Contract code can mutate a cached
dict in place (e.g. `listing = otc_listing[id]; listing['status'] = 'EXECUTED'`), and a
failed transaction reverts pending writes but not that in-place change. Whether the
mutated object is still cached therefore changes later results. With a wall clock, a
syncing node replays days of blocks within minutes and keeps entries that the live
network had long expired; on mainnet this diverged at block 930594.
"""
import logging
import unittest

from cometbft.abci.v1beta3.types_pb2 import RequestFinalizeBlock
from google.protobuf.timestamp_pb2 import Timestamp

from fixtures.mock_constants import MockConstants
from utils import setup_fixtures, teardown_fixtures
from xian.xian_abci import Xian

logging.disable(logging.CRITICAL)

SIX_HOURS = 6 * 3600
KEY = "con_test.listing:1"


class TestDriverCacheClock(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):
        setup_fixtures()
        self.app = await Xian.create(constants=MockConstants)
        self.driver = self.app.client.raw_driver

    async def asyncTearDown(self):
        teardown_fixtures()

    async def test_finalize_block_sets_clock_to_block_time(self):
        request = RequestFinalizeBlock(
            height=1, time=Timestamp(seconds=1_700_000_000, nanos=500_000_000)
        )
        await self.app.finalize_block(request)
        self.assertEqual(self.app.block_clock, 1_700_000_000.5)

    async def test_cache_expires_after_six_hours_of_block_time(self):
        self.app.block_clock = 1_000_000.0
        self.driver.cache[KEY] = {"status": "OPEN"}

        self.app.block_clock += SIX_HOURS - 1
        self.assertIsNotNone(self.driver.cache.get(KEY))

        self.app.block_clock += 2
        self.assertIsNone(self.driver.cache.get(KEY))

    async def test_cache_ignores_wall_clock(self):
        # Many blocks can be replayed in the same wall-clock second during sync; with no
        # block time passing, nothing may expire, and with six hours of block time passing
        # in no wall-clock time, the entry must expire.
        self.app.block_clock = 1_000_000.0
        self.driver.cache[KEY] = {"status": "OPEN"}
        self.assertIsNotNone(self.driver.cache.get(KEY))
        self.app.block_clock += SIX_HOURS + 1
        self.assertIsNone(self.driver.cache.get(KEY))

    async def test_in_place_mutation_not_served_after_block_time_expiry(self):
        # A block writes the listing: it goes to disk and the same object into the cache.
        self.app.block_clock = 1_000_000.0
        self.driver.set(KEY, {"status": "OPEN"})
        self.driver.hard_apply(str(1_000_000 * 10**9))

        # A later failed tx mutates the cached object in place; nothing is written.
        self.driver.find(KEY)["status"] = "EXECUTED"
        self.assertEqual(self.driver.find(KEY)["status"], "EXECUTED")

        # Six hours of block time later the live network read it from disk again.
        self.app.block_clock += SIX_HOURS + 1
        self.assertEqual(self.driver.find(KEY)["status"], "OPEN")


if __name__ == "__main__":
    unittest.main()
