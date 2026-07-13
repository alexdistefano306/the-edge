"""Per-league calibration (Task F3, spec §4.1.6): `scan.load_calibration` and
`scan.apply_calibration` become league-aware. Each league resolves its own
calibrator model + `calibration.json` + expected weight-vector length (via
`calibrator.expected_weight_count`) instead of the old hardcoded `len(w) == 6`
gate. A league with no calibrator model defined -- WNBA, this slice -- always
yields `cal_p=None` (ranks on raw prob_over, which board.py already handles) and
never even attempts a network fetch. MLB keeps its exact pre-F3 calibrator
behavior byte-identically."""
import edge.scan as scan


class _Resp:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


def _boom(*a, **kw):
    raise AssertionError("must not fetch: no calibrator model defined for this league")


def test_wnba_load_calibration_is_none_without_fetching(monkeypatch):
    monkeypatch.setattr(scan.requests, "get", _boom)
    monkeypatch.setenv("ML_CALIBRATION_URL_WNBA", "https://x.test/wnba-calibration.json")
    assert scan.load_calibration("wnba") is None


def test_apply_calibration_leaves_cal_p_none_for_wnba():
    proj = {"mu": 10.0, "prob_over": 0.62, "variance_class": "medium"}
    weights = scan.load_calibration("wnba")   # None: no WNBA calibrator model this slice
    out = scan.apply_calibration(proj, "Points", weights)
    assert out["cal_p"] is None


def test_mlb_load_calibration_unchanged_behavior(monkeypatch):
    monkeypatch.setenv("ML_CALIBRATION_URL", "https://x.test/mlb-calibration.json")
    monkeypatch.setattr(
        scan.requests, "get",
        lambda url, timeout=30: _Resp({"weights": [0.0, 1.0, 0.0, 0.0, 0.0, 0.0]}))
    w = scan.load_calibration("mlb")
    assert w == [0.0, 1.0, 0.0, 0.0, 0.0, 0.0]
    assert scan.load_calibration() == w        # default arg is still 'mlb'


def test_mlb_load_calibration_rejects_wrong_length(monkeypatch):
    # Per-league length check (calibrator.expected_weight_count) replaces the old
    # hardcoded len(w) == 6, but MLB's own expected length (6) is unchanged.
    monkeypatch.setenv("ML_CALIBRATION_URL", "https://x.test/mlb-calibration.json")
    monkeypatch.setattr(scan.requests, "get",
                         lambda url, timeout=30: _Resp({"weights": [0.0, 1.0]}))
    assert scan.load_calibration("mlb") is None


def test_mlb_load_calibration_missing_env_is_none(monkeypatch):
    monkeypatch.delenv("ML_CALIBRATION_URL", raising=False)
    assert scan.load_calibration("mlb") is None
    assert scan.load_calibration() is None


def test_mlb_apply_calibration_output_unchanged():
    proj = {"mu": 6.2, "prob_over": 0.71, "variance_class": "stable"}
    weights = [0.0, 1.0, 0.0, 0.0, 0.0, 0.0]        # identity-ish: sigmoid(logit(p)) = p
    out = scan.apply_calibration(proj, "Strikeouts", weights)
    assert abs(out["cal_p"] - 0.71) < 1e-3
