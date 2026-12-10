\getenv n_trips CITYBIKE_TRIPS
\if :{?n_trips}
\else
    \set n_trips 10000000
\endif
\set n_stations 500
\set n_bikes 20000
SELECT GREATEST(1000, :n_trips / 10) AS n_riders \gset

\echo 'CityBike: loading' :n_stations 'stations,' :n_bikes 'bikes,' :n_riders 'riders,' :n_trips 'trips'

SELECT setseed(0.42);

INSERT INTO station
SELECT s,
       'Station ' || to_char(s, 'FM000'),
       (ARRAY['Centre', 'North', 'South', 'East', 'West', 'Harbour', 'University', 'Park'])[1 + (s % 8)],
       point(12.45 + 0.008 * ((s - 1) % 25) + (random() - 0.5) * 0.004,
             55.60 + 0.006 * ((s - 1) / 25) + (random() - 0.5) * 0.003),
       10 + floor(random() * 30)::int,
       date '2018-01-01' + floor(random() * 2000)::int
FROM generate_series(1, :n_stations) AS s;

INSERT INTO bike
SELECT b,
       (ARRAY['Classic', 'Classic', 'Classic', 'E-Bike', 'E-Bike', 'Cargo'])[1 + floor(random() * 6)::int],
       date '2019-01-01' + floor(random() * 2500)::int,
       random() < 0.95
FROM generate_series(1, :n_bikes) AS b;

INSERT INTO rider
SELECT r,
       substr(md5(r::text), 1, 12) || '.' || r || '@'
           || (ARRAY['example.com', 'example.org', 'example.net'])[1 + (r % 3)],
       'Rider ' || r,
       1950 + floor(random() * 59)::int,
       CASE WHEN u < 0.60 THEN 'casual' WHEN u < 0.85 THEN 'monthly' ELSE 'annual' END,
       (ARRAY['DK', 'DK', 'DK', 'DK', 'DK', 'DK', 'SE', 'SE', 'DE', 'NO', 'GB', 'NL'])[1 + floor(random() * 12)::int],
       date '2020-01-01' + floor(random() * 1760)::int
FROM (SELECT r, random() AS u FROM generate_series(1, :n_riders) AS r) AS x;

INSERT INTO trip (trip_id, rider_id, bike_id, start_station_id, end_station_id,
                  started_at, ended_at, distance_m, price_cents, status, start_pos)
SELECT g.i,
       g.rider_id,
       g.bike_id,
       g.s_id,
       CASE WHEN g.u_round < 0.10 THEN g.s_id ELSE g.e_id END,
       g.started_at,
       g.started_at + make_interval(secs => g.dur_s),
       GREATEST(200, (g.dur_s * (3.0 + 2.5 * g.u_speed))::int),
       100 + 15 * ceil(g.dur_s / 60.0)::int,
       CASE WHEN g.u_status < 0.96  THEN 'completed'
            WHEN g.u_status < 0.99  THEN 'cancelled'
            WHEN g.u_status < 0.999 THEN 'disputed'
            ELSE 'lost' END,
       point(s.location[0] + (g.u_x - 0.5) * 0.004,
             s.location[1] + (g.u_y - 0.5) * 0.003)
FROM (
    SELECT i,
           1 + floor(:n_riders   * power(random(), 1.5))::int AS rider_id,
           1 + floor(:n_bikes    * random())::int             AS bike_id,
           1 + floor(:n_stations * power(random(), 2))::int   AS s_id,
           1 + floor(:n_stations * power(random(), 2))::int   AS e_id,
           random() AS u_round,
           timestamptz '2024-11-01 00:00:00+00'
               + (i::double precision / :n_trips) * interval '730 days'
               + random() * interval '10 minutes'             AS started_at,
           LEAST(14399, (180 + (-ln(1 - random()) * 720))::int) AS dur_s,
           random() AS u_speed, random() AS u_status, random() AS u_x, random() AS u_y
    FROM generate_series(1, :n_trips) AS i
) AS g
JOIN station AS s ON s.station_id = g.s_id
ORDER BY g.i;

-- keys are added after the load, which is faster
ALTER TABLE trip ADD CONSTRAINT trip_pkey PRIMARY KEY (trip_id);
ALTER TABLE trip
    ADD CONSTRAINT trip_rider_fk         FOREIGN KEY (rider_id)         REFERENCES rider,
    ADD CONSTRAINT trip_bike_fk          FOREIGN KEY (bike_id)          REFERENCES bike,
    ADD CONSTRAINT trip_start_station_fk FOREIGN KEY (start_station_id) REFERENCES station,
    ADD CONSTRAINT trip_end_station_fk   FOREIGN KEY (end_station_id)   REFERENCES station;

VACUUM (ANALYZE) station;
VACUUM (ANALYZE) bike;
VACUUM (ANALYZE) rider;
VACUUM (ANALYZE) trip;

\echo 'CityBike: load finished'
