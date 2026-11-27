from app.engine import calculate, level_range_for, load_rules
from app.schemas import Card, CardStatus, Regularity


def c(i, act, status="confirmed", reg="regular", needs=True):
    return Card(id=i, activity_id=act, source_quote="x", status=status, regularity=reg, needs_help=needs)


START = [c("1", "meal_prep"), c("2", "body_care"), c("3", "shopping"), c("4", "cleaning"), c("5", "laundry"), c("6", "incontinence")]


def test_start_state_is_105_level_2():
    r = calculate(START)
    assert r.total_hours == 105 and r.level_range == 2 and r.next_threshold == 120


def test_threshold_is_exclusive_120_is_still_level_2():
    r = calculate(START + [c("7", "moving_inside")])
    assert r.total_hours == 120 and r.level_range == 2 and r.margin_to_next == 0


def test_medication_pushes_over_120():
    r = calculate(START + [c("7", "moving_inside"), c("8", "medication")])
    assert r.total_hours == 123 and r.level_range == 3 and r.subsidy_hint and r.pflegegeld_eur == 592.60


def test_unconfirmed_cards_never_count():
    r = calculate(START + [c("7", "moving_inside", status="proposed")])
    assert r.total_hours == 105 and r.ignored_unconfirmed == 1


def test_removed_cards_never_count():
    assert calculate(START + [c("7", "moving_inside", status="removed")]).total_hours == 105


def test_occasional_help_is_a_note_not_hours():
    r = calculate(START + [c("7", "dressing", reg="occasional")])
    assert r.total_hours == 105 and [n.activity_id for n in r.assessor_notes] == ["dressing"]


def test_same_activity_counts_once():
    assert calculate([c("1", "medication"), c("2", "medication")]).total_hours == 3


def test_auxiliary_group_cap():
    rules = load_rules()
    five = [c(str(i), a) for i, a in enumerate(["shopping", "cleaning", "laundry", "heating", "mobility_outside"])]
    assert calculate(five, rules).total_hours == 50


def test_no_help_needed_is_ignored():
    assert calculate([c("1", "medication", needs=False)]).total_hours == 0


def test_levels_boundaries():
    rules = load_rules()
    assert [level_range_for(h, rules) for h in (65, 66, 95, 96, 120, 121, 160, 161)] == [0, 1, 1, 2, 2, 3, 3, 4]


def test_disclaimer_and_draft_flag_present():
    r = calculate([])
    assert "assessor" in r.disclaimer.lower() or "gutachter" in r.disclaimer.lower()
    assert r.rules_verified is False
