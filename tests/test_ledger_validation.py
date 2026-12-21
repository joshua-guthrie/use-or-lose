from copy import deepcopy

from useorlose.ledger import apply_fixes_to_leave_year, validate_leave_year


def make_bad_leave_year():
    return {
        "starting_balances": {"annual": 40.0},
        "transactions": [
            {"date": "2026-1-32", "category": "annual", "direction": "used", "hours": 4.0, "status": "reconciled"},
            {"date": "2026-01-11", "category": "badcat", "direction": "used", "hours": 4.0},
            {"date": "2026-01-12", "category": "annual", "direction": "nonsense", "hours": -3},
        ],
    }


def test_validate_find_issues():
    ly = make_bad_leave_year()
    issues = validate_leave_year(ly)
    assert any(i["type"] == "date" for i in issues)
    assert any(i["type"] == "category" for i in issues)
    assert any(i["type"] == "direction" for i in issues)


def test_apply_fixes_normalizes_dates():
    ly = {
        "transactions": [
            {"date": "2026-1-11", "category": "annual", "direction": "used", "hours": 4.0, "status": "reconciled"}
        ]
    }
    issues = validate_leave_year(ly)
    fixed = apply_fixes_to_leave_year(ly, issues)
    assert fixed["transactions"][0]["date"] == "2026-01-11"


def test_noncanonical_date_is_reported_with_its_canonical_fix():
    ly = {
        "transactions": [
            {"date": "2026-1-11", "category": "annual", "direction": "used", "hours": 4.0, "status": "reconciled"}
        ]
    }

    issues = validate_leave_year(ly)

    assert issues == [
        {
            "type": "date",
            "path": "transactions[0].date",
            "message": "Non-canonical date: 2026-1-11",
            "fix": {"date": "2026-01-11"},
        }
    ]


def test_invalid_category_direction_and_negative_hours_are_reported_at_exact_paths():
    ly = {
        "transactions": [
            {"date": "2026-01-11", "category": "badcat", "direction": "used", "hours": 4.0},
            {"date": "2026-01-12", "category": "annual", "direction": "nonsense", "hours": 4.0},
            {"date": "2026-01-13", "category": "annual", "direction": "used", "hours": -3},
        ]
    }

    issues = validate_leave_year(ly)

    by_type = {issue["type"]: issue for issue in issues}
    assert by_type["category"] == {
        "type": "category",
        "path": "transactions[0].category",
        "message": "Invalid category: badcat",
    }
    assert by_type["direction"] == {
        "type": "direction",
        "path": "transactions[1].direction",
        "message": "Invalid direction: nonsense",
    }
    assert by_type["hours"] == {
        "type": "hours",
        "path": "transactions[2].hours",
        "message": "Negative hours: -3.0",
    }
    # Only date issues carry a fix; the invalid values are reported, never
    # auto-invented into something valid.
    assert all("fix" not in issue for issue in issues)


def test_validate_leaves_the_input_unchanged():
    ly = make_bad_leave_year()
    before = deepcopy(ly)

    validate_leave_year(ly)

    assert ly == before


def test_apply_fixes_only_normalizes_dates_and_leaves_everything_else_alone():
    ly = {
        "starting_balances": {"annual": 40.0},
        "transactions": [
            {"date": "2026-1-11", "category": "annual", "direction": "used", "hours": 4.0, "status": "reconciled"},
            {"date": "2026-01-11", "category": "badcat", "direction": "used", "hours": 4.0},
            {"date": "2026-01-12", "category": "annual", "direction": "nonsense", "hours": -3},
        ],
    }

    fixed = apply_fixes_to_leave_year(ly, validate_leave_year(ly))

    assert fixed["transactions"][0]["date"] == "2026-01-11"
    # Invalid values are reported, not auto-invented into valid ones.
    assert fixed["transactions"][1]["category"] == "badcat"
    assert fixed["transactions"][2]["direction"] == "nonsense"
    assert fixed["transactions"][2]["hours"] == -3


def test_an_invalid_date_is_reported_without_an_invented_fix():
    ly = {
        "transactions": [
            {"date": "2026-1-32", "category": "annual", "direction": "used", "hours": 4.0, "status": "reconciled"}
        ]
    }

    issues = validate_leave_year(ly)

    assert issues == [{"type": "date", "path": "transactions[0].date", "message": "Invalid date: 2026-1-32"}]
    # Nothing to apply: the row is left exactly as it was.
    assert apply_fixes_to_leave_year(ly, issues)["transactions"][0]["date"] == "2026-1-32"


def test_applying_a_freshly_validated_second_pass_gives_the_same_result():
    ly = {
        "starting_balances": {"annual": 10.0},
        "transactions": [
            {"date": "2026-1-11", "category": "annual", "direction": "used", "hours": 4.0, "status": "reconciled"},
            {"date": "2026-2-3", "category": "badcat", "direction": "used", "hours": 4.0},
        ],
    }

    once = apply_fixes_to_leave_year(ly, validate_leave_year(ly))
    twice = apply_fixes_to_leave_year(once, validate_leave_year(once))

    assert twice == once
    # The original input is untouched by either pass.
    assert ly["transactions"][0]["date"] == "2026-1-11"
