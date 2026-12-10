ALTER TABLE rider ADD CONSTRAINT rider_email_key UNIQUE (email);

CREATE INDEX trip_rider_time ON trip (rider_id, started_at);

CREATE INDEX trip_station_time ON trip (start_station_id, started_at) INCLUDE (price_cents);

CREATE INDEX trip_open_issues ON trip (started_at) WHERE status IN ('disputed', 'lost');

CREATE INDEX trip_time_brin ON trip USING brin (started_at);

ANALYZE rider;
ANALYZE trip;
