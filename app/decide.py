"""The decision rules (docs/SPEC.md sections 5 and 6). Plain code, no network calls."""

SAID, MISSED, UNSURE, WRONG, NOT_CHECKED = "SAID", "MISSED", "UNSURE", "WRONG", "NOT_CHECKED"

# Chosen on the 40 "tune" handovers only (see docs/SPEC.md section 5).
HIGH = 0.7
LOW = 0.2


def decide(mentioned, contradicted, high=HIGH, low=LOW) -> str:
    """Turn two probabilities into one result for one clip."""
    if mentioned is None or contradicted is None:
        return NOT_CHECKED
    if contradicted >= high:
        return WRONG
    if mentioned >= high and contradicted < low:
        return SAID
    if mentioned <= low and contradicted < low:
        return MISSED
    return UNSURE


def combine(old, new) -> str:
    """Update a fact after a later clip. `old` is None for the first clip."""
    if old is None or new in (SAID, WRONG):
        return new
    if new == NOT_CHECKED and old not in (MISSED, WRONG):
        return NOT_CHECKED  # the new clip may have contradicted it; we cannot know
    return old


def replay(events):
    """Work out where a fact stands now.

    `events` has one (mentioned, contradicted, tapped) per clip, oldest first.
    Returns (result, confirmed_by_tap).
    """
    result, confirmed = None, False
    for mentioned, contradicted, tapped in events:
        new = decide(mentioned, contradicted)
        result = combine(result, new)
        if new in (WRONG, NOT_CHECKED):
            confirmed = False  # an earlier tap cannot vouch for a later clip
        if tapped:
            confirmed = True
    return result, confirmed


def card_colour(facts) -> str:
    """Each fact needs `result`, `confirmed` and `importance`."""
    checked = [f for f in facts if f["result"] is not None]
    if not checked:
        return "none"
    open_facts = [f for f in checked if not f["confirmed"]]
    gaps = [f for f in open_facts if f["result"] in (MISSED, WRONG)]
    if any(f["importance"] == "critical" for f in gaps):
        return "red"
    if any(f["result"] == NOT_CHECKED for f in open_facts):
        return "grey"
    if any(f["result"] == UNSURE for f in open_facts):
        return "blue"
    if gaps:
        return "yellow"
    return "green"
