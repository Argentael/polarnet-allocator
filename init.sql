BEGIN;
CREATE TABLE IF NOT EXISTS polarnet_slots(
 uid bigint PRIMARY KEY, squad text NOT NULL,
 hold_until timestamptz NOT NULL DEFAULT '-infinity'
);
COMMIT;
