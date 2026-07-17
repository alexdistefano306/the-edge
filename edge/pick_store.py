"""Supabase-backed pick/bet store — the pick-log system of record after the Airtable
retirement (spec docs/superpowers/specs/2026-07-14-the-edge-pickstore-supabase-migration-design.md).

Shim-first: this module keeps the SAME method names and the SAME ``{"id", "fields": {...}}``
record shape the old Airtable clients (edge/airtable.AirtableClient, edge/bets.BetsClient,
edge/clv.PicksClvClient) exposed, so the storage-agnostic logic in ``grade_run`` /
``settle_run`` / ``clv`` / ``scorecard`` consumes it byte-for-byte unchanged. Only the
backend behind the ``open_table`` / ``open_bets_table`` / ``open_picks_table`` factories
changes.

The store speaks PostgREST (Supabase's auto-generated REST API) over plain HTTPS with the
same ``requests`` library the rest of ``edge/`` already uses — no supabase-py SDK
dependency. Field dicts are keyed by the Airtable *display names* the callers expect;
this module translates display-name <-> Postgres column at the boundary (see the schema in
migrations/0001_pickstore.sql).

Config: ``SUPABASE_URL`` + ``SUPABASE_KEY`` (the service-role key for the crons). If either
is unset the factories raise a clear "configure Supabase" error — Airtable is retired, there
is no silent fallback.
"""
import json
import os

import requests

# Airtable display name -> Postgres column (picks table). The pure-logic consumers read and
# write field dicts keyed by these display names; the store maps them to columns here so
# every caller stays unchanged.
PICKS_COLUMNS = {
    "Player": "player",
    "Sport": "sport",
    "Prop Type": "prop_type",
    "Line": "line",
    "Direction": "direction",
    "Result": "result",
    "Pick Date": "pick_date",
    "Game Date": "game_date",
    "Team": "team",
    "Opponent": "opponent",
    "Confidence %": "confidence_pct",
    "Bet Status": "bet_status",
    "Edge Score": "edge_score",
    "Odds": "odds",
    "Model Version": "model_version",
    "Actual Value": "actual_value",
    "Notes": "notes",
    "Edge Type": "edge_type",
    "Key Factors": "key_factors",
    "Reasoning": "reasoning",
    "Blind Projection": "blind_projection",
    "Reveal Delta": "reveal_delta",
    "Model Agreement": "model_agreement",
    "Data Gaps Hit": "data_gaps_hit",
    "Model P(over)": "model_p_over",
    "Baseline Lean": "baseline_lean",
    "Closing Line": "closing_line",
    "CLV": "clv",
    "Closing Captured At": "closing_captured_at",
}

# Airtable display name -> Postgres column (bets table).
BETS_COLUMNS = {
    "Date": "date",
    "Platform": "platform",
    "Play Type": "play_type",
    "Size": "size",
    "Legs": "legs",
    "Stake": "stake",
    "Multiplier": "multiplier",
    "Potential Payout": "potential_payout",
    "Result": "result",
    "Hits": "hits",
    "Actual P/L": "actual_pl",
    "Settled By": "settled_by",
    "Feed": "feed",
    "Notes": "notes",
}

PICKS_BY_COLUMN = {col: name for name, col in PICKS_COLUMNS.items()}
BETS_BY_COLUMN = {col: name for name, col in BETS_COLUMNS.items()}


def _to_record(row, by_column):
    """A PostgREST row (snake_case columns) -> the Airtable-shaped ``{"id", "fields"}``
    record the consumers expect. ``id`` is lifted out of ``fields`` and SQL NULLs are
    dropped, mirroring Airtable (which omits empty fields) so ``fields.get(...)`` reads
    behave identically."""
    fields = {}
    for col, val in row.items():
        if col == "id" or val is None:
            continue
        name = by_column.get(col)
        if name is not None:
            fields[name] = val
    return {"id": row.get("id"), "fields": fields}


def _to_columns(patch, columns):
    """A patch keyed by Airtable display names -> a column-keyed dict for PostgREST.
    Raises on an unknown field name so a typo surfaces loudly instead of silently
    dropping a write."""
    out = {}
    for name, val in patch.items():
        col = columns.get(name)
        if col is None:
            raise KeyError(f"unknown pick-store field {name!r}")
        out[col] = val
    return out


def _raise_for_status(resp, what):
    if resp.status_code >= 300:
        try:
            body = resp.text
        except Exception:
            body = ""
        raise RuntimeError(f"Supabase {what} failed ({resp.status_code}): {body[:300]}")


class SupabaseRest:
    """Thin PostgREST transport (select / insert / update) over ``requests``. Injectable
    for tests via ``http`` (any object exposing ``get`` / ``post`` / ``patch``)."""

    def __init__(self, url, key, http=requests, timeout=30):
        self.base = url.rstrip("/") + "/rest/v1"
        self.key = key
        self.http = http
        self.timeout = timeout

    def _headers(self, extra=None):
        h = {"apikey": self.key,
             "Authorization": f"Bearer {self.key}",
             "Content-Type": "application/json"}
        if extra:
            h.update(extra)
        return h

    def select(self, table, params):
        r = self.http.get(f"{self.base}/{table}", headers=self._headers(),
                          params=params, timeout=self.timeout)
        _raise_for_status(r, f"select {table}")
        return r.json()

    def insert(self, table, row):
        r = self.http.post(f"{self.base}/{table}",
                           headers=self._headers({"Prefer": "return=representation"}),
                           json=row, timeout=self.timeout)
        _raise_for_status(r, f"insert {table}")
        data = r.json()
        return data[0] if isinstance(data, list) else data

    def update(self, table, row_id, patch):
        r = self.http.patch(f"{self.base}/{table}",
                            headers=self._headers({"Prefer": "return=representation"}),
                            params={"id": f"eq.{row_id}"}, json=patch,
                            timeout=self.timeout)
        _raise_for_status(r, f"update {table}")
        data = r.json()
        return data[0] if isinstance(data, list) else data

    @classmethod
    def from_env(cls, http=requests):
        url = os.environ.get("SUPABASE_URL")
        key = os.environ.get("SUPABASE_KEY")
        if not url or not key:
            raise RuntimeError(
                "configure Supabase: set SUPABASE_URL and SUPABASE_KEY "
                "(Airtable is retired — there is no fallback). Run "
                "migrations/0001_pickstore.sql in the Supabase SQL editor first; "
                "see docs/the-edge-runbook.md.")
        return cls(url, key, http=http)


class PicksStore:
    """Picks-table client. Method names + return shapes match the old
    ``AirtableClient`` (log_pick / get_ungraded / set_grade) and ``PicksClvClient``
    (get_unscored / write), plus ``won_lost_picks`` for the scorecard read."""

    def __init__(self, rest):
        self.rest = rest

    # ---- writes ----
    def log_pick(self, p):
        """Create one Pending pick from a pick dict (same input keys the old
        AirtableClient.log_pick took). None-valued optionals are dropped."""
        row = {
            "player": p["player"],
            "sport": p["sport"],
            "prop_type": p["prop_type"],
            "line": p["line"],
            "direction": p["direction"],
            "result": "Pending",
            "pick_date": p.get("pick_date"),
            "game_date": p.get("game_date"),
            "team": p.get("team"),
            "opponent": p.get("opponent"),
            "confidence_pct": p.get("confidence"),
            "model_version": p.get("model_version", "v3.0"),
            "notes": p.get("notes", ""),
        }
        row = {k: v for k, v in row.items() if v is not None}
        return _to_record(self.rest.insert("picks", row), PICKS_BY_COLUMN)

    def set_grade(self, record_id, result, actual):
        row = self.rest.update("picks", record_id,
                               {"result": result, "actual_value": actual})
        return _to_record(row, PICKS_BY_COLUMN)

    def write(self, record_id, patch):
        row = self.rest.update("picks", record_id, _to_columns(patch, PICKS_COLUMNS))
        return _to_record(row, PICKS_BY_COLUMN)

    # ---- reads ----
    def get_ungraded(self, sport="MLB"):
        rows = self.rest.select("picks",
                                {"sport": f"eq.{sport}", "result": "eq.Pending"})
        return [_to_record(r, PICKS_BY_COLUMN) for r in rows]

    def get_unscored(self, dates):
        """Picks awaiting a closing line: closing_captured_at IS NULL, a real line, and
        game_date in the lookback window. The nullable timestamp replaces Airtable's
        ``Closing Captured At = ''`` text sentinel (spec §4), so this is a clean IS NULL."""
        rows = self.rest.select("picks", {
            "closing_captured_at": "is.null",
            "line": "gt.0",
            "game_date": f"in.({','.join(dates)})",
        })
        return [_to_record(r, PICKS_BY_COLUMN) for r in rows]

    def won_lost_picks(self):
        """Every decided pick (Result in Win/Loss) — the scorecard's read (spec §5).
        Replaces clv_run_cli's old ``.all(formula="OR({Result}='Win',{Result}='Loss')")``."""
        rows = self.rest.select("picks", {"result": "in.(Win,Loss)"})
        return [_to_record(r, PICKS_BY_COLUMN) for r in rows]


class BetsStore:
    """Bets-ledger client. Method names + return shapes match the old ``BetsClient``
    (get_pending / parse_legs / settle)."""

    def __init__(self, rest):
        self.rest = rest

    def get_pending(self):
        rows = self.rest.select("bets", {"result": "eq.Pending"})
        return [_to_record(r, BETS_BY_COLUMN) for r in rows]

    def parse_legs(self, record):
        """The slip's Legs list. ``legs`` is a jsonb column, so PostgREST already
        returns a Python list/dict — but a CSV-imported or text value is decoded too,
        preserving the old JSON-string contract."""
        raw = record.get("fields", {}).get("Legs", "")
        if not raw:
            return []
        if isinstance(raw, (list, dict)):
            return raw
        return json.loads(raw)

    def settle(self, record_id, result, hits, actual_pl):
        """Write a settled result. A None P/L (a Flex partial pending its payout rule)
        writes Result + Hits and leaves P/L and the auto-stamp off for manual settlement
        — same contract as the old BetsClient.settle."""
        patch = {"result": result, "hits": hits}
        if actual_pl is not None:
            patch["actual_pl"] = actual_pl
            patch["settled_by"] = "auto"
        return _to_record(self.rest.update("bets", record_id, patch), BETS_BY_COLUMN)


def open_picks_store(http=requests):
    """Live Supabase-backed PicksStore from SUPABASE_URL / SUPABASE_KEY."""
    return PicksStore(SupabaseRest.from_env(http=http))


def open_bets_store(http=requests):
    """Live Supabase-backed BetsStore from SUPABASE_URL / SUPABASE_KEY."""
    return BetsStore(SupabaseRest.from_env(http=http))
