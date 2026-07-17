-- 0001_pickstore.sql — The Edge pick-log store (Airtable → Supabase migration, spec
-- docs/superpowers/specs/2026-07-14-the-edge-pickstore-supabase-migration-design.md §4).
--
-- Run ONCE in the Supabase SQL editor (or: psql "$SUPABASE_DB_URL" -f
-- migrations/0001_pickstore.sql). Creates the two tables the Python crons
-- (grade/settle/clv), the dashboard, and the skill all read/write. Columns mirror the
-- Airtable field inventory the recon mapped; enum-ish columns carry CHECK constraints,
-- and the old `Closing Captured At = ''` text-sentinel hack is replaced by a real
-- nullable `closing_captured_at timestamptz` (so clv.get_unscored filters IS NULL).
--
-- gen_random_uuid() is provided by the pgcrypto extension (bundled + enabled on Supabase
-- projects by default; the CREATE EXTENSION below is a harmless no-op if already present).

create extension if not exists pgcrypto;

-- ---------------------------------------------------------------------------
-- picks — every logged pick (BET or NO BET). Written by the skill (log) + the
-- grade/clv crons (grade result + closing-line backfill); read by scorecard + dashboard.
-- ---------------------------------------------------------------------------
create table if not exists picks (
    id                  uuid primary key default gen_random_uuid(),
    player              text not null,
    sport               text,
    prop_type           text,
    line                numeric,
    direction           text,
    result              text default 'Pending',
    pick_date           date,
    game_date           date,
    team                text,
    opponent            text,
    confidence_pct      numeric,
    bet_status          text,
    edge_score          numeric,
    odds                numeric,
    model_version       text,
    actual_value        numeric,
    notes               text,
    edge_type           text,
    key_factors         text[],
    reasoning           text,
    blind_projection    numeric,
    reveal_delta        numeric,
    model_agreement     text,
    data_gaps_hit       text,
    model_p_over        numeric,
    baseline_lean       text,
    closing_line        numeric,
    clv                 numeric,
    closing_captured_at timestamptz,   -- nullable; IS NULL == "not yet CLV-scored"

    constraint picks_sport_chk
        check (sport is null or sport in
               ('NBA','NHL','MLB','WNBA','LoL','CS2','Tennis')),
    constraint picks_direction_chk
        check (direction is null or direction in ('Over','Under')),
    constraint picks_result_chk
        check (result is null or result in
               ('Pending','Win','Loss','Push','Void')),
    constraint picks_bet_status_chk
        check (bet_status is null or bet_status in
               ('STRONG BET','BET','NO BET')),
    constraint picks_edge_type_chk
        check (edge_type is null or edge_type in
               ('Structural','Situational','Statistical','Market','Other')),
    constraint picks_model_agreement_chk
        check (model_agreement is null or model_agreement in
               ('agrees','disagrees','no_model')),
    constraint picks_baseline_lean_chk
        check (baseline_lean is null or baseline_lean in ('Over','Under'))
);

-- Hot read paths: grade cron (sport + result=Pending), clv cron (unscored by game_date),
-- scorecard (result in Win/Loss), dashboard (today's picks by game_date).
create index if not exists picks_sport_result_idx   on picks (sport, result);
create index if not exists picks_game_date_idx       on picks (game_date);
create index if not exists picks_result_idx          on picks (result);
create index if not exists picks_unscored_idx        on picks (game_date)
    where closing_captured_at is null;

-- ---------------------------------------------------------------------------
-- bets — the real-money slip ledger (Build 2b auto-settle). Written by the dashboard
-- (createBet) + the settle cron (auto-settle); `legs` is the slip's leg list as jsonb.
-- ---------------------------------------------------------------------------
create table if not exists bets (
    id                uuid primary key default gen_random_uuid(),
    date              date,
    platform          text,
    play_type         text,
    size              numeric,
    legs              jsonb,
    stake             numeric,
    multiplier        numeric,
    potential_payout  numeric,
    result            text default 'Pending',
    hits              numeric,
    actual_pl         numeric,
    settled_by        text,
    feed              text,
    notes             text,

    constraint bets_result_chk
        check (result is null or result in
               ('Pending','Win','Loss','Push','Partial','Void')),
    constraint bets_feed_chk
        check (feed is null or feed in ('reasoning','market-ev','live-ev'))
);

create index if not exists bets_result_idx on bets (result);
create index if not exists bets_date_idx   on bets (date);
