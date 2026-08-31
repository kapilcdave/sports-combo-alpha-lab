import pytest

from pmus_combo_probe import (
    SAFE_GATEWAY_POST_PATHS,
    discover_probes,
    gateway_session_post,
    parse_leg,
)


def side(description, long, price):
    return {"description": description, "long": long, "price": str(price)}


def market(slug, market_type, question, sides):
    return {
        "slug": slug,
        "sportsMarketType": market_type,
        "question": question,
        "comboEnabled": True,
        "marketSides": sides,
    }


def test_tennis_exact_score_maps_to_short_winner_side():
    event = {
        "slug": "wta-a-b",
        "title": "Alice Able vs. Bea Baker",
        "markets": [
            market(
                "exact-0-2",
                "tennis_match_exact_score",
                "Baker wins 2-0",
                [side("Yes", True, 0.2), side("No", False, 0.8)],
            ),
            market(
                "winner",
                "tennis_match_winner",
                "Alice Able vs. Bea Baker",
                [side("Alice Able", True, 0.45), side("Bea Baker", False, 0.55)],
            ),
        ],
    }
    probes = discover_probes([event])
    assert len(probes) == 1
    assert probes[0].implied_outcome_side == "NO"
    assert probes[0].naive_independence_price == pytest.approx(0.11)
    assert probes[0].logical_joint_price == pytest.approx(0.2)


def test_soccer_exact_score_maps_to_home_win_and_draw():
    event = {
        "slug": "soccer-a-b",
        "title": "Alpha FC vs. Beta FC",
        "markets": [
            market(
                "game-exact-score-2-1",
                "soccer_game_exact_score",
                "Will A vs B finish A wins 2-1?",
                [side("Yes", True, 0.12), side("No", False, 0.88)],
            ),
            market(
                "game-exact-score-1-1",
                "soccer_game_exact_score",
                "Will A vs B finish Draw 1-1?",
                [side("Yes", True, 0.11), side("No", False, 0.89)],
            ),
            market(
                "alpha-win",
                "soccer_team_full_time_winner",
                "Will Alpha FC win against Beta FC?",
                [side("Yes", True, 0.5), side("No", False, 0.5)],
            ),
            market(
                "draw",
                "soccer_team_full_time_winner",
                "Will the match Alpha FC vs Beta FC end in a draw?",
                [side("Yes", True, 0.3), side("No", False, 0.7)],
            ),
        ],
    }
    probes = discover_probes([event])
    assert {p.implied_leg_slug for p in probes} == {"alpha-win", "draw"}


def test_ufc_method_maps_to_fighter_side():
    event = {
        "slug": "ufc-a-b",
        "title": "Ann Ace vs. Bev Bolt",
        "markets": [
            market(
                "ann-ko",
                "ufc_method_of_victory",
                "Will Ann Ace win by KO, TKO, or DQ in Ann Ace vs Bev Bolt",
                [side("Yes", True, 0.2), side("No", False, 0.8)],
            ),
            market(
                "winner",
                "ufc_fight_winner",
                "Ann Ace vs. Bev Bolt",
                [side("Ann Ace", True, 0.6), side("Bev Bolt", False, 0.4)],
            ),
        ],
    }
    probes = discover_probes([event])
    assert len(probes) == 1
    assert probes[0].implied_outcome_side == "YES"


def test_gateway_surface_is_read_only(monkeypatch):
    assert SAFE_GATEWAY_POST_PATHS == {
        "/v1/combos/validate",
        "/v1/combos/preview",
    }
    with pytest.raises(ValueError, match="refusing"):
        gateway_session_post("/v1/combos/rfqs", {"legs": []}, "secret")


def test_leg_parser():
    assert parse_leg("market:NO") == {
        "marketSlug": "market",
        "outcomeSide": "OUTCOME_SIDE_NO",
    }
