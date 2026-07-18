import pytest

from edge.discrepancy import compute_line_board, SHARP_BOOKS


def rec(book, line, player="Sabrina Ionescu", prop_type="Points", league="wnba"):
    """One record = one book quoting one line for a player+stat (a book on an alt
    ladder contributes several)."""
    return {"league": league, "player": player, "prop_type": prop_type,
            "line": line, "book": book}


def only(board):
    """Assert exactly one qualifying entry and return it."""
    assert len(board) == 1
    return board[0]


def test_basic_app_outlier_high_bets_under():
    # Five books at 16.5, PrizePicks alone at 18.5 -> bet UNDER at PrizePicks.
    board = compute_line_board([
        rec("pinnacle", 16.5), rec("fanduel", 16.5), rec("dk", 16.5),
        rec("underdog", 16.5), rec("parlayplay", 16.5),
        rec("prizepicks", 18.5),
    ])
    e = only(board)
    assert e["consensus"] == 16.5
    assert e["agree"] == 5
    assert e["book_count"] == 6
    assert len(e["outliers"]) == 1
    o = e["outliers"][0]
    assert o["book"] == "prizepicks"
    assert o["line"] == 18.5
    assert o["delta"] == 2.0
    assert o["kind"] == "bet"
    assert o["side"] == "under"
    assert e["top_delta"] == 2.0
    assert e["rel_delta"] == pytest.approx(2.0 / 16.5)


def test_app_outlier_low_bets_over():
    # Outlier line below consensus -> the mispriced side is OVER at that book.
    board = compute_line_board([
        rec("pinnacle", 16.5), rec("fanduel", 16.5), rec("dk", 16.5),
        rec("prizepicks", 14.5),
    ])
    o = only(board)["outliers"][0]
    assert o["book"] == "prizepicks"
    assert o["side"] == "over"
    assert o["kind"] == "bet"
    assert o["delta"] == 2.0


def test_sharp_outlier_is_informational_no_bet():
    # Only Pinnacle off the pack -> sharp move, informational, no side/bet.
    board = compute_line_board([
        rec("fanduel", 16.5), rec("dk", 16.5), rec("underdog", 16.5),
        rec("prizepicks", 16.5),
        rec("pinnacle", 18.5),
    ])
    e = only(board)
    assert e["agree"] == 4
    o = e["outliers"][0]
    assert o["book"] == "pinnacle"
    assert o["kind"] == "sharp_move"
    assert o["side"] is None
    assert o["delta"] == 2.0


def test_fewer_than_three_books_dropped():
    board = compute_line_board([
        rec("pinnacle", 16.5), rec("prizepicks", 18.5),
    ])
    assert board == []


def test_tied_modal_value_dropped():
    # 2 books at 16.5, 2 at 17.5 -> no strict consensus -> drop.
    board = compute_line_board([
        rec("pinnacle", 16.5), rec("fanduel", 16.5),
        rec("dk", 17.5), rec("prizepicks", 17.5),
    ])
    assert board == []


def test_modal_held_by_one_book_dropped():
    # Three books, three different lines -> scattered, no consensus -> drop.
    board = compute_line_board([
        rec("pinnacle", 16.5), rec("fanduel", 17.5), rec("prizepicks", 18.5),
    ])
    assert board == []


def test_outlier_under_half_point_is_not_qualifying():
    # 16.5 mode, one book at 16.6 (0.1 off) -> no qualifying outlier -> drop.
    board = compute_line_board([
        rec("pinnacle", 16.5), rec("fanduel", 16.5), rec("dk", 16.5),
        rec("prizepicks", 16.6),
    ])
    assert board == []


def test_alt_ladder_book_represented_by_its_median():
    # PrizePicks quotes an alt ladder [1.5, 2.5, 3.5]; it is represented by 2.5.
    board = compute_line_board([
        rec("pinnacle", 1.5), rec("fanduel", 1.5), rec("dk", 1.5),
        rec("prizepicks", 1.5), rec("prizepicks", 2.5), rec("prizepicks", 3.5),
    ])
    e = only(board)
    assert e["lines"]["prizepicks"] == 2.5
    assert e["consensus"] == 1.5
    assert e["agree"] == 3
    o = e["outliers"][0]
    assert o["book"] == "prizepicks"
    assert o["line"] == 2.5
    assert o["delta"] == 1.0
    assert o["side"] == "under"


def test_multi_outlier_both_directions_ordered_by_delta():
    # Consensus 16.5 held by 3 sharps; one app high (delta 3.0 -> under), one app
    # low (delta 1.0 -> over). Two outliers, ordered by delta desc.
    board = compute_line_board([
        rec("pinnacle", 16.5), rec("fanduel", 16.5), rec("dk", 16.5),
        rec("prizepicks", 19.5),
        rec("underdog", 15.5),
    ])
    e = only(board)
    assert e["agree"] == 3
    assert e["book_count"] == 5
    assert [o["book"] for o in e["outliers"]] == ["prizepicks", "underdog"]
    assert [o["delta"] for o in e["outliers"]] == [3.0, 1.0]
    assert e["outliers"][0]["side"] == "under"
    assert e["outliers"][1]["side"] == "over"
    assert e["top_delta"] == 3.0


def test_ranking_agree_count_dominates_delta():
    # A 5-vs-1 with a small delta must outrank a 3-vs-1 with a huge delta.
    five_vs_one = [
        rec("pinnacle", 10.5, player="Five"), rec("fanduel", 10.5, player="Five"),
        rec("dk", 10.5, player="Five"), rec("underdog", 10.5, player="Five"),
        rec("parlayplay", 10.5, player="Five"),
        rec("prizepicks", 11.5, player="Five"),   # delta 1.0
    ]
    three_vs_one = [
        rec("pinnacle", 10.5, player="Three"), rec("fanduel", 10.5, player="Three"),
        rec("dk", 10.5, player="Three"),
        rec("prizepicks", 20.5, player="Three"),  # delta 10.0
    ]
    # Feed the weaker (by agree) group first to prove sort, not input order, wins.
    board = compute_line_board(three_vs_one + five_vs_one)
    assert [e["player"] for e in board] == ["Five", "Three"]
    assert board[0]["agree"] == 5
    assert board[1]["agree"] == 3


def test_ranking_rel_delta_breaks_agree_ties():
    # Equal agree (3): 1.0 off a 1.5 line beats 1.0 off a 21.5 line (relative).
    small_line = [
        rec("pinnacle", 1.5, player="SmallLine"), rec("fanduel", 1.5, player="SmallLine"),
        rec("dk", 1.5, player="SmallLine"),
        rec("prizepicks", 2.5, player="SmallLine"),   # delta 1.0, rel ~0.667
    ]
    big_line = [
        rec("pinnacle", 21.5, player="BigLine"), rec("fanduel", 21.5, player="BigLine"),
        rec("dk", 21.5, player="BigLine"),
        rec("prizepicks", 22.5, player="BigLine"),    # delta 1.0, rel ~0.047
    ]
    board = compute_line_board(big_line + small_line)
    assert [e["player"] for e in board] == ["SmallLine", "BigLine"]
    assert board[0]["rel_delta"] > board[1]["rel_delta"]


def test_lines_dict_has_every_book_and_empty_input():
    assert compute_line_board([]) == []
    board = compute_line_board([
        rec("pinnacle", 16.5), rec("fanduel", 16.5), rec("dk", 16.5),
        rec("prizepicks", 18.5),
    ])
    e = only(board)
    assert e["lines"] == {"pinnacle": 16.5, "fanduel": 16.5, "dk": 16.5,
                          "prizepicks": 18.5}


def test_case_insensitive_book_names():
    # Mixed-case book names canonicalize to lowercase keys and classify correctly.
    board = compute_line_board([
        rec("PINNACLE", 16.5), rec("FanDuel", 16.5), rec("DK", 16.5),
        rec("PrizePicks", 18.5),
    ])
    e = only(board)
    assert set(e["lines"].keys()) == {"pinnacle", "fanduel", "dk", "prizepicks"}
    o = e["outliers"][0]
    assert o["book"] == "prizepicks"        # lowercased
    assert o["kind"] == "bet"               # PrizePicks classified as app


def test_case_insensitive_sharp_classification():
    # A mixed-case sharp book off the pack is still a sharp_move, not a bet.
    board = compute_line_board([
        rec("FanDuel", 16.5), rec("DK", 16.5),
        rec("Underdog", 16.5), rec("prizepicks", 16.5),
        rec("Pinnacle", 18.5),
    ])
    o = only(board)["outliers"][0]
    assert o["book"] == "pinnacle"
    assert o["kind"] == "sharp_move"
    assert o["side"] is None


def test_input_records_not_mutated():
    records = [
        rec("pinnacle", 16.5), rec("fanduel", 16.5), rec("dk", 16.5),
        rec("prizepicks", 18.5),
    ]
    snapshot = [dict(r) for r in records]
    compute_line_board(records)
    assert records == snapshot


def test_sharp_books_default_constant():
    assert SHARP_BOOKS == frozenset({"pinnacle", "fanduel", "dk"})


def test_custom_sharp_books_reclassifies():
    # Passing a different sharp set changes app/sharp direction semantics.
    board = compute_line_board([
        rec("pinnacle", 16.5), rec("fanduel", 16.5), rec("dk", 16.5),
        rec("prizepicks", 18.5),
    ], sharp_books=frozenset({"prizepicks"}))
    o = only(board)["outliers"][0]
    assert o["kind"] == "sharp_move"
    assert o["side"] is None
