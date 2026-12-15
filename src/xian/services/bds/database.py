import json
import asyncio
import asyncpg

from loguru import logger
from xian.services.bds.config import Config


def result_to_json(result):
    results = []
    for row in result:
        row_dict = dict(row)
        results.append(row_dict)

    # Convert the list of dictionaries to JSON
    return json.dumps(results, default=str)


class DB:

    def __init__(self, config: Config):
        self.cfg = config
        self.pool = None
        # Queries queued for the current block, written by commit_batch_to_disk()
        self.batch = []
        # finalize_block() schedules commits without awaiting them, so while a node
        # syncs several can be in flight at once. Run them one at a time, in order.
        self._commit_lock = asyncio.Lock()

    async def init_pool(self):
        # Create a temporary connection to the default database to check/create the target database
        temp_conn = await asyncpg.connect(
            user=self.cfg.get('db_user'),
            password=self.cfg.get('db_pass'),
            database='postgres',  # Connect to the default 'postgres' database
            host=self.cfg.get('db_host'),
            port=self.cfg.get('db_port')
        )
        try:
            # Check if the target database exists
            result = await temp_conn.fetchval(
                "SELECT 1 FROM pg_database WHERE datname = $1",
                self.cfg.get('db_name')
            )
            if not result:
                # Create the target database if it does not exist
                await temp_conn.execute(
                    f"CREATE DATABASE {self.cfg.get('db_name')}"
                )
        finally:
            await temp_conn.close()

        # Now create the connection pool to the target database
        self.pool = await asyncpg.create_pool(
            user=self.cfg.get('db_user'),
            password=self.cfg.get('db_pass'),
            database=self.cfg.get('db_name'),
            host=self.cfg.get('db_host'),
            port=self.cfg.get('db_port')
        )

    async def execute(self, query: str, params: list = []):
        """
        This is meant for INSERT, UPDATE and DELETE statements
        that usually don't return data
        """
        async with self.pool.acquire() as connection:
            try:
                result = await connection.execute(query, *params)
                return result
            except Exception as e:
                logger.exception(f'Error while executing SQL: {e}')
                raise e

    def add_query_to_batch(self, query: str, args: list):
        self.batch.append((query, args))

    async def commit_batch_to_disk(self):
        # Take this block's queries before the first await. Queries queued while this
        # commit runs belong to the next block and go into a fresh batch, so no query
        # is executed by two overlapping commits or dropped when one of them finishes.
        batch, self.batch = self.batch, []
        if not batch:
            return

        async with self._commit_lock:
            async with self.pool.acquire() as connection:
                try:
                    # One transaction per block: all of its rows are written or none
                    async with connection.transaction():
                        for query, params in batch:
                            await connection.execute(query, *params)
                except Exception as e:
                    logger.exception(f'Error while executing SQL: {e}')
                    raise e

    async def fetch(self, query: str, params: list = []):
        """
        This is meant for SELECT statements that return data
        """
        async with self.pool.acquire() as connection:
            try:
                result = await connection.fetch(query, *params)
                return result
            except Exception as e:
                logger.exception(f'Error while executing SQL: {e}')
                raise e

    async def has_entries(self, table_name: str) -> bool:
        try:
            result = await self.fetch(f"SELECT COUNT(*) as count FROM {table_name}")
            logger.debug(result)
            return result[0]['count'] > 0
        except Exception as e:
            logger.exception(e)
            return False
