from app.core.insights import compare_weeks, distraction_kind, distraction_kinds


def test_kind_prefers_the_activity_then_the_app_then_the_site():
    assert distraction_kind({"activity": "Shopping", "app": "", "domain": "amazon.com"}) == "Shopping"
    assert distraction_kind({"activity": "Outside Chrome", "app": "Messages"}) == "Messages (app)"
    assert distraction_kind({"activity": "Away"}) == "Away from the computer"
    assert distraction_kind({"domain": "reddit.com"}) == "reddit.com"
    assert distraction_kind(None) == "Unknown"


def test_shares_count_only_distracted_scores():
    rows = [({"activity": "Shopping"}, True)] * 3 + [({"activity": "Watching videos"}, True)] + [({"activity": "Writing"}, False)] * 6
    r = distraction_kinds(rows)
    assert r["kinds"][0] == {"kind": "Shopping", "count": 3, "share": 0.75}
    assert r["distractedScores"] == 4 and r["allScores"] == 10


def test_small_kinds_are_grouped_as_other():
    rows = [({"domain": f"site{i}.com"}, True) for i in range(10)]
    r = distraction_kinds(rows, top=3)
    assert len(r["kinds"]) == 4 and r["kinds"][-1] == {"kind": "Other", "count": 7, "share": 0.7}


def test_week_change():
    r = compare_weeks({"sessions": 5, "minutes": 300, "avgFocus": 0.8, "distractedShare": 0.1},
                      {"sessions": 3, "minutes": 200, "avgFocus": 0.7, "distractedShare": None})
    assert r["change"] == {"sessions": 2, "minutes": 100, "avgFocus": 0.1, "distractedShare": None}
