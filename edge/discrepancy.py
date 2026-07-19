"""Cross-book line-discrepancy detection (pure, no I/O). Feed 2 fetches every
book's raw prop lines each cycle, collapses them to one consensus line, and
throws the per-book disagreement away. This module keeps that disagreement:
given one record per book per quoted line, it surfaces props where the pack
agrees and a single book is off (five books at Points 16.5, PrizePicks alone at
18.5 -> bet UNDER at PrizePicks). Task 2 wires it into the EV run; nothing here
touches the network, files, or edge.data.* -- only stdlib."""
from collections import Counter, defaultdict
from statistics import median

# Books whose lone disagreement reads as a sharp move, not a bet: the lone sharp
# is usually right and the pack stale, so it's informational (no bet pill).
# Every other book is an app/DFS board whose outlier line is the mispriced side
# to bet back toward consensus.
SHARP_BOOKS = frozenset({"pinnacle", "fanduel", "dk"})


def compute_line_board(records, sharp_books=SHARP_BOOKS):
    """records: iterable of dicts, each {"league": str, "player": str,
    "prop_type": str, "line": float, "book": str}. One record per book PER
    quoted line (a book quoting alt ladders contributes several records for the
    same player+stat). `book` may be any casing ('PrizePicks','pinnacle').
    Returns a list of qualifying discrepancy entries, best signal first.

    A group (league, player, prop_type) qualifies only when >=3 distinct books
    quote it, one line value is held by >=2 books AND strictly more than any
    other value (a scattered or tied group has no consensus and is dropped), and
    at least one book sits >=0.5 off that consensus. Input records are never
    mutated."""
    # Group records by (league, player, prop_type), preserving first-seen order.
    groups = defaultdict(list)
    for r in records:
        groups[(r["league"], r["player"], r["prop_type"])].append(r)

    entries = []
    for (league, player, prop_type), recs in groups.items():
        # One line per book: the median of every line that book quotes here, so
        # an alt ladder ([1.5, 2.5, 3.5] -> 2.5) collapses to a single value.
        by_book = defaultdict(list)
        for r in recs:
            by_book[str(r["book"]).lower()].append(float(r["line"]))
        lines = {book: median(vals) for book, vals in by_book.items()}

        book_count = len(lines)
        if book_count < 3:
            continue

        # Consensus = the modal line value; agree = how many books hold it.
        ranked = Counter(lines.values()).most_common()
        consensus, agree = ranked[0]
        if agree < 2:
            continue
        # Strict consensus: the mode must beat every other value outright; a tie
        # for most-common means no consensus, so drop the group.
        if len(ranked) > 1 and ranked[1][1] >= agree:
            continue

        # Qualifying outliers: >=0.5 off consensus. Books off by <0.5 are neither
        # "agree" nor a qualifying outlier -- they stay in `lines` but drive
        # nothing.
        outliers = []
        for book, line in lines.items():
            delta = abs(line - consensus)
            if delta < 0.5:
                continue
            if book in sharp_books:
                kind, side = "sharp_move", None
            else:
                kind = "bet"
                side = "under" if line > consensus else "over"
            outliers.append({"book": book, "line": line, "delta": delta,
                             "kind": kind, "side": side})
        if not outliers:
            continue
        outliers.sort(key=lambda o: o["delta"], reverse=True)

        top_delta = outliers[0]["delta"]
        entries.append({
            "league": league, "player": player, "prop_type": prop_type,
            "lines": lines,
            "consensus": consensus,
            "agree": agree,
            "book_count": book_count,
            "outliers": outliers,
            "top_delta": top_delta,
            # Relative to the line size so a 1.0 gap off 1.5 outranks 1.0 off 21.5.
            "rel_delta": top_delta / max(consensus, 0.5),
        })

    # Strongest signal first: more agreement wins, then larger relative gap.
    # sort is stable, so entries fully tied on both keys keep input order.
    entries.sort(key=lambda e: (e["agree"], e["rel_delta"]), reverse=True)
    return entries
