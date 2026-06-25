"""Python client for the Bets ledger table (Build 2b auto-settle). Mirrors
edge/airtable.py: inject a table (real pyairtable Table or a fake) so settlement
logic stays testable without live network calls."""
import json
import os

BASE_ID = "appZnLemex9T5mqfj"
BETS_TABLE_ID = "tblNWQpLulcDeT0d6"


def open_bets_table():
    """Live pyairtable Table for the Bets ledger, from AIRTABLE_API_KEY (PAT)."""
    from pyairtable import Table
    key = os.environ["AIRTABLE_API_KEY"]
    base = os.environ.get("AIRTABLE_BASE_ID", BASE_ID)
    table = os.environ.get("AIRTABLE_BETS_TABLE_ID", BETS_TABLE_ID)
    return Table(key, base, table)


class BetsClient:
    def __init__(self, table):
        self.table = table

    def get_pending(self):
        """All slips still awaiting a result."""
        return self.table.all(formula="{Result}='Pending'")

    def parse_legs(self, record):
        """Decode the Legs JSON blob into a list of leg dicts (empty if absent)."""
        raw = record.get("fields", {}).get("Legs", "")
        return json.loads(raw) if raw else []

    def settle(self, record_id, result, hits, actual_pl):
        """Write a settled result. Stamps 'Settled By' = auto and records the P/L only
        when one is known; a None P/L (e.g. a Flex partial pending its payout rule) writes
        Result + Hits and leaves the P/L and auto-stamp off for manual settlement."""
        fields = {"Result": result, "Hits": hits}
        if actual_pl is not None:
            fields["Actual P/L"] = actual_pl
            fields["Settled By"] = "auto"
        return self.table.update(record_id, fields)
