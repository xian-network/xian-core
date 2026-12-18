# SQL Scripts

This directory contains standalone SQL scripts for BDS database operations.

## Available Scripts

### `fix_value_numeric.py`
Fixes the `value_numeric` columns in `state` and `state_changes` tables to properly handle scientific notation.

**Usage:**
```bash
cd xian-core/src/xian/services/bds/
python sql_scripts/fix_value_numeric.py
```

**What it does:**
- Drops existing `value_numeric` columns
- Recreates them with regex that supports scientific notation (e.g., `1e10`, `2.5E-3`)
- Recreates the index on `state.value_numeric`

**⚠️ Important:** 
- Backup your database before running
- This will recalculate all `value_numeric` values which may take time on large databases

## Adding New Scripts

When adding new SQL scripts to this folder:
1. Create a descriptive filename
2. Add proper logging and error handling  
3. Include a docstring explaining what the script does
4. Update this README with usage instructions

### Online upgrade for event queries

For a populated database, run the following command from this directory
before restarting BDS. New databases get the same indexes at initialization.

```sh
psql -X -U postgres -d xian -f index_event_queries.sql
```

The script builds indexes concurrently, so run it outside a transaction.
Check that both indexes are valid if an earlier build was interrupted.
BDS initialization also resets direct grants for the dedicated
`readonly_user` role to SELECT and enables read-only transactions by default.
Reconnect PostGraphile after initialization so its pool picks up the setting.
