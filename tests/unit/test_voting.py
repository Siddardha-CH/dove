import pytest

import voting


def test_parse_ranking_accepts_ties_and_implicitly_ranks_omitted_candidates():
    assert voting.parse_ranking("1 = Beta", ["Alpha", "Beta", "Gamma"]) == [
        ["Alpha", "Beta"],
        ["Gamma"],
    ]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "ranking is empty"),
        ("Alpha > Alpha", "appears twice"),
        ("Unknown", "Unknown candidate"),
    ],
)
def test_parse_ranking_rejects_invalid_ballots(text, message):
    with pytest.raises(voting.BallotError, match=message):
        voting.parse_ranking(text, ["Alpha", "Beta"])


def test_parse_grades_requires_every_candidate_and_enforces_bounds():
    with pytest.raises(voting.BallotError, match="grade every candidate"):
        voting.parse_grades("Alpha: 3", ["Alpha", "Beta"], 5)
    with pytest.raises(voting.BallotError, match="between 0 and 5"):
        voting.parse_grades("Alpha: 6, Beta: 2", ["Alpha", "Beta"], 5)


def test_evaluate_returns_explicit_error_when_no_ballots_were_cast():
    result = voting.evaluate("plurality", "single", [], ["Alpha", "Beta"])

    assert result.winners == []
    assert result.error == "No ballots were cast."


def test_two_round_uses_first_choices_then_runs_off_between_top_two():
    ballots = [[["Alpha"], ["Beta"], ["Gamma"]] for _ in range(3)] + [
        [["Beta"], ["Gamma"], ["Alpha"]],
        [["Beta"], ["Gamma"], ["Alpha"]],
        [["Gamma"], ["Beta"], ["Alpha"]],
        [["Gamma"], ["Beta"], ["Alpha"]],
    ]

    result = voting.evaluate(
        "two_round", "ranking", ballots, ["Alpha", "Beta", "Gamma"]
    )

    assert result.winners == ["Beta"]
    assert [round_result.stage for round_result in result.rounds] == [
        "first_round",
        "runoff",
    ]
    first_round, runoff = result.rounds
    assert first_round.scores == {"Alpha": "3", "Beta": "2", "Gamma": "2"}
    assert runoff.scores == {"Alpha": "3", "Beta": "4"}
    assert {candidate for level in runoff.order for candidate in level} == {
        "Alpha",
        "Beta",
    }


def test_two_round_with_two_candidates_reports_valid_round_results():
    result = voting.evaluate(
        "two_round",
        "ranking",
        [[["Alpha"], ["Beta"]], [["Beta"], ["Alpha"]]],
        ["Alpha", "Beta"],
    )

    assert result.error is None
    assert [round_result.scores for round_result in result.rounds] == [
        {"Alpha": "1", "Beta": "1"},
        {"Alpha": "1", "Beta": "1"},
    ]
