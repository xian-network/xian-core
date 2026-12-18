-- Existing live databases only. Run with psql in autocommit mode before
-- restarting BDS so schema initialization can skip the two index builds.
\set ON_ERROR_STOP on
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_events_contract_event_id ON public.events (contract, event, id);
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_events_contract_event_created ON public.events (contract, event, created DESC);
ANALYZE public.events;
