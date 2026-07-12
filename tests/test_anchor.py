"""Pure math for the cross-app probability tiers."""
from edge.anchor import (SHARPNESS_MIN_N, app_book_rows, exclude_book,
                         sharpness_report)


def _entry(by_book):
    ps = list(by_book.values())
    return {"p_over": sum(ps) / len(ps), "books": sorted(by_book), "by_book": by_book}


def test_exclude_book_recomputes_without_target():
    e = _entry({"fliff": 0.60, "rebet": 0.50, "onyxodds": 0.55})
    out = exclude_book(e, "fliff")
    assert out["books"] == ["onyxodds", "rebet"]
    assert abs(out["p_over"] - 0.525) < 1e-12


def test_exclude_book_returns_none_below_min_books():
    assert exclude_book(_entry({"fliff": 0.60, "rebet": 0.50}), "fliff") is None
    assert exclude_book({"p_over": 0.6, "books": ["fliff"]}, "rebet") is None  # no by_book


def test_sharpness_report_thresholds():
    sharp = {("k%d" % i, 1.5): {"p_over": 0.55, "books": ["pinnacle"]} for i in range(SHARPNESS_MIN_N)}
    close = {k: {"p_over": 0.556, "books": ["prophetx"], "by_book": {"prophetx": 0.556}} for k in sharp}
    far = {k: {"p_over": 0.60, "books": ["fliff"], "by_book": {"fliff": 0.60}} for k in sharp}
    assert sharpness_report(close, sharp)["anchor_grade"] is True
    assert sharpness_report(far, sharp)["anchor_grade"] is False
    thin = dict(list(close.items())[: SHARPNESS_MIN_N - 1])
    assert sharpness_report(thin, sharp) == {"n": SHARPNESS_MIN_N - 1, "median_gap": 0.006, "anchor_grade": False}


def test_sharpness_ignores_one_sided_rows():
    sharp = {("k", 1.5): {"p_over": 0.55, "books": ["pinnacle"], "one_sided": True}}
    app = {("k", 1.5): {"p_over": 0.55, "books": ["prophetx"]}}
    assert sharpness_report(app, sharp)["n"] == 0


def test_app_book_rows_extracts_american_prices():
    props = [{"player": "A", "prop_type": "Shots", "line": 1.5,
              "platforms": ["PrizePicks", "fliff"],
              "odds_by_platform": {
                  "PrizePicks": None,
                  "fliff": {"over": {"american": -150}, "under": {"american": 120}}}}]
    rows = app_book_rows(props)
    assert rows == [{"book": "fliff", "player": "A", "prop_type": "Shots", "line": 1.5,
                     "over_american": -150, "under_american": 120}]
