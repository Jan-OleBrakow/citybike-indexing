CREATE EXTENSION IF NOT EXISTS pageinspect;
CREATE EXTENSION IF NOT EXISTS pgstattuple;
CREATE EXTENSION IF NOT EXISTS pg_prewarm;

CREATE TABLE station (
    station_id  integer PRIMARY KEY,
    name        text    NOT NULL,
    district    text    NOT NULL,
    location    point   NOT NULL,
    capacity    integer NOT NULL CHECK (capacity > 0),
    opened_on   date    NOT NULL
);

CREATE TABLE bike (
    bike_id       integer PRIMARY KEY,
    model         text    NOT NULL,
    purchased_on  date    NOT NULL,
    in_service    boolean NOT NULL
);

CREATE TABLE rider (
    rider_id      integer PRIMARY KEY,
    email         text    NOT NULL,
    full_name     text    NOT NULL,
    birth_year    integer NOT NULL,
    membership    text    NOT NULL CHECK (membership IN ('casual', 'monthly', 'annual')),
    country       char(2) NOT NULL,
    signed_up_on  date    NOT NULL
);

CREATE TABLE trip (
    trip_id           bigint      NOT NULL,
    rider_id          integer     NOT NULL,
    bike_id           integer     NOT NULL,
    start_station_id  integer     NOT NULL,
    end_station_id    integer     NOT NULL,
    started_at        timestamptz NOT NULL,
    ended_at          timestamptz NOT NULL,
    during            tstzrange   GENERATED ALWAYS AS (tstzrange(started_at, ended_at)) STORED,
    distance_m        integer     NOT NULL,
    price_cents       integer     NOT NULL,
    status            text        NOT NULL
                      CHECK (status IN ('completed', 'cancelled', 'disputed', 'lost')),
    start_pos         point       NOT NULL,
    CHECK (ended_at > started_at AND ended_at < started_at + interval '4 hours')
);
