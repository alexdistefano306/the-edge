from edge.prerank import prerank_score, prerank


def test_bigger_prob_gap_scores_higher():
    near = prerank_score(prob_over=0.55, variance_class="stable")
    far = prerank_score(prob_over=0.75, variance_class="stable")
    assert far > near


def test_stable_beats_volatile_at_equal_gap():
    s = prerank_score(prob_over=0.70, variance_class="stable")
    v = prerank_score(prob_over=0.70, variance_class="volatile")
    assert s > v


def test_prerank_sorts_and_truncates():
    items = [
        {"prob_over": 0.52, "variance_class": "volatile"},
        {"prob_over": 0.80, "variance_class": "stable"},
        {"prob_over": 0.65, "variance_class": "medium"},
    ]
    top = prerank(items, top_n=2)
    assert len(top) == 2
    assert top[0]["prob_over"] == 0.80
