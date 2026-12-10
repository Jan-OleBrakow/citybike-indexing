ALTER TABLE rider DROP CONSTRAINT IF EXISTS rider_email_key;
DROP INDEX IF EXISTS trip_rider_time;
DROP INDEX IF EXISTS trip_station_time;
DROP INDEX IF EXISTS trip_open_issues;
DROP INDEX IF EXISTS trip_time_brin;

-- indexes left behind by an interrupted experiment
DO $cleanup$
DECLARE
    idx regclass;
BEGIN
    FOR idx IN
        SELECT indexrelid::regclass FROM pg_index
        WHERE indrelid IN ('trip'::regclass, 'rider'::regclass)
          AND indexrelid::regclass::text ~ '^(e[0-9]+_|ev_)'
    LOOP
        EXECUTE format('DROP INDEX %s', idx);
    END LOOP;
END
$cleanup$;
