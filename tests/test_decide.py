import pytest

from app.decide import (MISSED, NOT_CHECKED, SAID, UNSURE, WRONG, card_colour, combine, decide,
                        replay)


@pytest.mark.parametrize("m, c, expected", [
    (0.96, 0.01, SAID), (0.7, 0.0, SAID), (0.7, 0.199, SAID),
    (0.03, 0.02, MISSED), (0.2, 0.0, MISSED), (0.2, 0.199, MISSED),
    (0.0, 0.7, WRONG), (0.99, 0.7, WRONG), (0.99, 0.95, WRONG),
    (0.699, 0.0, UNSURE), (0.201, 0.0, UNSURE), (0.5, 0.5, UNSURE),
    (0.9, 0.2, UNSURE), (0.1, 0.2, UNSURE), (0.1, 0.699, UNSURE),
    (None, 0.1, NOT_CHECKED), (0.9, None, NOT_CHECKED), (None, 0.9, NOT_CHECKED),
    (None, None, NOT_CHECKED),
])
def test_decide(m, c, expected):
    assert decide(m, c) == expected


@pytest.mark.parametrize("old, new, expected", [
    (None, MISSED, MISSED), (None, NOT_CHECKED, NOT_CHECKED),
    (SAID, MISSED, SAID), (SAID, UNSURE, SAID), (SAID, WRONG, WRONG), (SAID, NOT_CHECKED, NOT_CHECKED),
    (MISSED, SAID, SAID), (MISSED, UNSURE, MISSED), (MISSED, WRONG, WRONG), (MISSED, NOT_CHECKED, MISSED),
    (WRONG, SAID, SAID), (WRONG, MISSED, WRONG), (WRONG, NOT_CHECKED, WRONG),
    (UNSURE, MISSED, UNSURE), (UNSURE, SAID, SAID), (UNSURE, NOT_CHECKED, NOT_CHECKED),
    (NOT_CHECKED, MISSED, NOT_CHECKED), (NOT_CHECKED, SAID, SAID),
])
def test_combine(old, new, expected):
    assert combine(old, new) == expected


SAY, SKIP, DENY, FAIL = (0.95, 0.01), (0.02, 0.01), (0.02, 0.95), (None, None)


@pytest.mark.parametrize("events, expected", [
    ([], (None, False)),
    ([(*SKIP, 0), (*SAY, 0)], (SAID, False)),
    ([(*DENY, 0), (*SAY, 0)], (SAID, False)),
    ([(*SKIP, 1)], (MISSED, True)),
    ([(*SKIP, 1), (*SKIP, 0)], (MISSED, True)),
    ([(*SKIP, 1), (*DENY, 0)], (WRONG, False)),
    ([(*SAY, 1), (*FAIL, 0)], (NOT_CHECKED, False)),
    ([(*SAY, 0), (*FAIL, 1)], (NOT_CHECKED, True)),
])
def test_replay(events, expected):
    assert replay(events) == expected


def f(result, importance="normal", confirmed=False):
    return {"result": result, "importance": importance, "confirmed": confirmed}


@pytest.mark.parametrize("facts, colour", [
    ([], "none"), ([f(None, "critical")], "none"),
    ([f(MISSED, "critical"), f(NOT_CHECKED), f(UNSURE)], "red"),
    ([f(WRONG, "critical"), f(SAID)], "red"),
    ([f(NOT_CHECKED), f(UNSURE), f(MISSED)], "grey"),
    ([f(UNSURE), f(MISSED)], "blue"),
    ([f(MISSED), f(SAID, "critical")], "yellow"), ([f(WRONG)], "yellow"),
    ([f(SAID), f(SAID, "critical")], "green"),
    ([f(MISSED, "critical", True), f(UNSURE, confirmed=True), f(SAID)], "green"),
    ([f(MISSED, "critical", True), f(MISSED)], "yellow"),
])
def test_card_colour(facts, colour):
    assert card_colour(facts) == colour
