#!/usr/bin/env python3
"""Read-only Polymarket US combo census and dependency probes.

This module intentionally has no RFQ creation, quote acceptance, or order code.
The only POST paths allowed are the consumer gateway's non-trading validate and
preview endpoints.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


GATEWAY = "https://gateway.polymarket.us"
RETAIL_API = "https://api.polymarket.us"
USER_AGENT = "sports-combo-alpha-lab/0.1"
SAFE_GATEWAY_POST_PATHS = frozenset(
    {"/v1/combos/validate", "/v1/combos/preview"}
)


@dataclass(frozen=True)
class Probe:
    relation: str
    event_slug: str
    event_title: str
    start_time: Optional[str]
    narrower_leg_slug: str
    narrower_outcome_side: str
    implied_leg_slug: str
    implied_outcome_side: str
    narrower_indicative_price: Optional[float]
    implied_indicative_price: Optional[float]
    naive_independence_price: Optional[float]
    logical_joint_price: Optional[float]
    indicative_nesting_gap: Optional[float]
    indicative_price_check: str

    @property
    def legs(self) -> List[Dict[str, str]]:
        return [
            {
                "marketSlug": self.narrower_leg_slug,
                "outcomeSide": "OUTCOME_SIDE_" + self.narrower_outcome_side,
            },
            {
                "marketSlug": self.implied_leg_slug,
                "outcomeSide": "OUTCOME_SIDE_" + self.implied_outcome_side,
            },
        ]


def http_json(
    url: str,
    method: str = "GET",
    body: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
    timeout: int = 30,
) -> Tuple[Optional[int], Any]:
    request_headers = {
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
    }
    if headers:
        request_headers.update(headers)
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        request_headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        url, data=data, headers=request_headers, method=method
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
            return response.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = raw
        return exc.code, payload
    except Exception as exc:  # network failures belong in the result artifact
        return None, {"error": type(exc).__name__, "message": str(exc)}


def public_get(path: str) -> Tuple[Optional[int], Any]:
    return http_json(GATEWAY + path)


def crawl_combo_events(
    query: str = "vs", max_pages: int = 50, delay_seconds: float = 0.05
) -> List[Dict[str, Any]]:
    """Enumerate combo-enabled sports events through the public Search API."""
    events: Dict[str, Dict[str, Any]] = {}
    for page in range(1, max_pages + 1):
        params = urllib.parse.urlencode(
            {
                "query": query,
                "comboEnabledOnly": "true",
                "limit": "100",
                "page": str(page),
            }
        )
        status, payload = public_get("/v1/search?" + params)
        if status != 200 or not isinstance(payload, dict):
            raise RuntimeError("search page %d failed with HTTP %s" % (page, status))
        batch = payload.get("events") or []
        if not batch:
            break
        before = len(events)
        for event in batch:
            event_id = str(event.get("id") or event.get("slug"))
            events[event_id] = event
        if len(events) == before or len(batch) < 50:
            break
        time.sleep(delay_seconds)
    return list(events.values())


def combo_markets(event: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [m for m in event.get("markets", []) if m.get("comboEnabled")]


def normalize_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.casefold())


def side_for_name(
    market: Dict[str, Any], name: str
) -> Tuple[Optional[str], Optional[float]]:
    wanted = normalize_name(name)
    matches: List[Tuple[str, Optional[float]]] = []
    for side in market.get("marketSides", []):
        candidate = normalize_name(str(side.get("description") or ""))
        if not candidate:
            continue
        if candidate == wanted or candidate.endswith(wanted) or wanted.endswith(candidate):
            matches.append(
                (
                    "YES" if side.get("long") else "NO",
                    optional_float(side.get("price")),
                )
            )
    return matches[0] if len(matches) == 1 else (None, None)


def price_for_outcome(market: Dict[str, Any], outcome_side: str) -> Optional[float]:
    want_long = outcome_side == "YES"
    for side in market.get("marketSides", []):
        if bool(side.get("long")) == want_long:
            return optional_float(side.get("price"))
    return None


def optional_float(value: Any) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def make_probe(
    relation: str,
    event: Dict[str, Any],
    narrower: Dict[str, Any],
    narrower_side: str,
    implied: Dict[str, Any],
    implied_side: str,
) -> Probe:
    p_narrow = price_for_outcome(narrower, narrower_side)
    p_implied = price_for_outcome(implied, implied_side)
    product = None
    gap = None
    check = "missing_indicative_price"
    if p_narrow is not None and p_implied is not None:
        product = p_narrow * p_implied
        gap = p_narrow - product
        check = (
            "ordered"
            if 0.0 <= p_narrow <= p_implied <= 1.0
            else "incoherent_or_noncomparable"
        )
    return Probe(
        relation=relation,
        event_slug=str(event.get("slug") or ""),
        event_title=str(event.get("title") or ""),
        start_time=event.get("startTime") or event.get("startDate"),
        narrower_leg_slug=str(narrower.get("slug") or ""),
        narrower_outcome_side=narrower_side,
        implied_leg_slug=str(implied.get("slug") or ""),
        implied_outcome_side=implied_side,
        narrower_indicative_price=p_narrow,
        implied_indicative_price=p_implied,
        naive_independence_price=product,
        logical_joint_price=p_narrow,
        indicative_nesting_gap=gap,
        indicative_price_check=check,
    )


def discover_probes(events: Iterable[Dict[str, Any]]) -> List[Probe]:
    """Find implications with no spread-sign or subject-identity ambiguity."""
    probes: List[Probe] = []
    for event in events:
        markets = combo_markets(event)

        tennis_winners = [
            m for m in markets if m.get("sportsMarketType") == "tennis_match_winner"
        ]
        if len(tennis_winners) == 1:
            winner_market = tennis_winners[0]
            for exact in markets:
                if exact.get("sportsMarketType") != "tennis_match_exact_score":
                    continue
                match = re.match(r"(.+?) wins \d+-\d+$", str(exact.get("question") or ""))
                if not match:
                    continue
                outcome_side, _ = side_for_name(winner_market, match.group(1))
                if outcome_side:
                    probes.append(
                        make_probe(
                            "tennis_exact_score_implies_winner",
                            event,
                            exact,
                            "YES",
                            winner_market,
                            outcome_side,
                        )
                    )

        soccer_winners = [
            m
            for m in markets
            if m.get("sportsMarketType") == "soccer_team_full_time_winner"
        ]
        title_parts = re.split(r"\s+vs\.?\s+", str(event.get("title") or ""), maxsplit=1)
        if soccer_winners and len(title_parts) == 2:
            home_name, away_name = title_parts
            for exact in markets:
                if exact.get("sportsMarketType") != "soccer_game_exact_score":
                    continue
                score = re.search(r"exact-score-(\d+)-(\d+)$", str(exact.get("slug") or ""))
                if not score:  # deliberately exclude the non-partition "other" bucket
                    continue
                home_score, away_score = map(int, score.groups())
                if home_score == away_score:
                    implied = next(
                        (
                            m
                            for m in soccer_winners
                            if "end in a draw" in str(m.get("question") or "").casefold()
                        ),
                        None,
                    )
                else:
                    team = home_name if home_score > away_score else away_name
                    prefix = "will " + team.casefold() + " win"
                    implied = next(
                        (
                            m
                            for m in soccer_winners
                            if str(m.get("question") or "").casefold().startswith(prefix)
                        ),
                        None,
                    )
                if implied:
                    probes.append(
                        make_probe(
                            "soccer_exact_score_implies_match_result",
                            event,
                            exact,
                            "YES",
                            implied,
                            "YES",
                        )
                    )

        ufc_winners = [
            m for m in markets if m.get("sportsMarketType") == "ufc_fight_winner"
        ]
        if len(ufc_winners) == 1:
            winner_market = ufc_winners[0]
            for method in markets:
                if method.get("sportsMarketType") != "ufc_method_of_victory":
                    continue
                match = re.match(
                    r"Will (.+?) win by ", str(method.get("question") or "")
                )
                if not match:  # draws imply neither fighter wins
                    continue
                outcome_side, _ = side_for_name(winner_market, match.group(1))
                if outcome_side:
                    probes.append(
                        make_probe(
                            "ufc_method_implies_winner",
                            event,
                            method,
                            "YES",
                            winner_market,
                            outcome_side,
                        )
                    )

    return sorted(probes, key=probe_sort_key)


def probe_sort_key(probe: Probe) -> Tuple[int, float, str]:
    comparable = probe.indicative_price_check == "ordered"
    gap = probe.indicative_nesting_gap or -1.0
    return (0 if comparable else 1, -gap, probe.narrower_leg_slug)


def compact_error(status: Optional[int], payload: Any) -> Dict[str, Any]:
    result: Dict[str, Any] = {"http_status": status}
    if isinstance(payload, dict):
        for key in ("code", "message", "error"):
            if key in payload:
                result[key] = payload[key]
        result["response_keys"] = sorted(payload.keys())
    elif payload:
        result["message"] = str(payload)[:240]
    return result


def load_env_file(path: Optional[str]) -> Dict[str, str]:
    values: Dict[str, str] = {}
    if not path:
        return values
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def retail_signed_get(path: str, credentials: Dict[str, str]) -> Tuple[Optional[int], Any]:
    """Sign one GET. The query string is intentionally excluded from the signature."""
    from cryptography.hazmat.primitives.asymmetric import ed25519

    key_id = credentials["POLYMARKET_API_KEY_ID"]
    secret = base64.b64decode(credentials["POLYMARKET_SECRET_KEY"])
    key = ed25519.Ed25519PrivateKey.from_private_bytes(secret[:32])
    timestamp = str(int(time.time() * 1000))
    bare_path = path.split("?", 1)[0]
    signature = base64.b64encode(
        key.sign((timestamp + "GET" + bare_path).encode("utf-8"))
    ).decode("ascii")
    return http_json(
        RETAIL_API + path,
        headers={
            "X-PM-Access-Key": key_id,
            "X-PM-Timestamp": timestamp,
            "X-PM-Signature": signature,
        },
    )


def retail_capability_probe(credentials: Dict[str, str]) -> Dict[str, Any]:
    checks = {
        "ordinary_authenticated_read": "/v1/portfolio/positions?limit=1",
        "rfq_beta_read": "/v1/rfqs/user-id",
        "combo_beta_read": "/v1/combos?symbol=probe-does-not-exist",
    }
    result: Dict[str, Any] = {}
    for name, path in checks.items():
        status, payload = retail_signed_get(path, credentials)
        result[name] = compact_error(status, payload)
    return result


def gateway_session_post(
    path: str, body: Dict[str, Any], bearer_token: Optional[str] = None
) -> Tuple[Optional[int], Any]:
    if path not in SAFE_GATEWAY_POST_PATHS:
        raise ValueError("refusing non-read-only gateway path: " + path)
    headers = {}
    if bearer_token:
        headers["Authorization"] = "Bearer " + bearer_token
    return http_json(GATEWAY + path, method="POST", body=body, headers=headers)


def summarize_audit(
    events: Sequence[Dict[str, Any]], probes: Sequence[Probe], config: Dict[str, Any]
) -> Dict[str, Any]:
    markets = [m for event in events for m in combo_markets(event)]
    relation_counts = Counter(probe.relation for probe in probes)
    market_type_counts = Counter(str(m.get("sportsMarketType")) for m in markets)
    ordered = [p for p in probes if p.indicative_price_check == "ordered"]
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "venue": "Polymarket US",
        "safety": "read_only_no_rfq_no_order",
        "config": {
            key: config.get(key)
            for key in (
                "minLegs",
                "maxLegs",
                "minStake",
                "maxStake",
                "maxPayout",
                "minimumTradeQty",
                "feeCoefficient",
            )
        },
        "census": {
            "events": len(events),
            "combo_enabled_markets": len(markets),
            "multi_market_events": sum(len(combo_markets(e)) > 1 for e in events),
            "market_type_counts": dict(market_type_counts.most_common()),
        },
        "dependency_probes": {
            "total": len(probes),
            "relation_counts": dict(sorted(relation_counts.items())),
            "indicative_prices_logically_ordered": len(ordered),
            "interpretation": (
                "For A implies B, the exact joint is P(A), not P(A)*P(B). "
                "Indicative prices rank probes only; they are not executable combo quotes."
            ),
            "top_25": [asdict(probe) for probe in ordered[:25]],
        },
    }


def write_or_print(payload: Dict[str, Any], output: Optional[str]) -> None:
    rendered = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    if output:
        destination = Path(output)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")


def audit_command(args: argparse.Namespace) -> int:
    config_status, config = public_get("/v1/combos/config")
    if config_status != 200 or not isinstance(config, dict):
        raise RuntimeError("combo config failed with HTTP %s" % config_status)
    events = crawl_combo_events(max_pages=args.max_pages)
    probes = discover_probes(events)
    result = summarize_audit(events, probes, config)

    if probes:
        payload = {"legs": probes[0].legs}
        status, response = gateway_session_post("/v1/combos/validate", payload)
        result["consumer_gateway_without_session"] = compact_error(status, response)

    credentials = load_env_file(args.env_file)
    for key in ("POLYMARKET_API_KEY_ID", "POLYMARKET_SECRET_KEY"):
        if os.environ.get(key):
            credentials[key] = os.environ[key]
    if all(credentials.get(k) for k in ("POLYMARKET_API_KEY_ID", "POLYMARKET_SECRET_KEY")):
        result["retail_api_capabilities"] = retail_capability_probe(credentials)
    else:
        result["retail_api_capabilities"] = {"status": "not_tested_no_credentials"}

    result["conclusion"] = {
        "alpha_status": "unproven_access_blocked",
        "next_decisive_test": (
            "Submit the first two-leg implication to validate. If it is accepted, "
            "preview both the dependent pair and an independent control."
        ),
    }
    write_or_print(result, args.output)
    return 0


def parse_leg(value: str) -> Dict[str, str]:
    try:
        slug, side = value.rsplit(":", 1)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("leg must be MARKET_SLUG:YES|NO") from exc
    side = side.upper()
    if not slug or side not in {"YES", "NO"}:
        raise argparse.ArgumentTypeError("leg must be MARKET_SLUG:YES|NO")
    return {"marketSlug": slug, "outcomeSide": "OUTCOME_SIDE_" + side}


def gateway_probe_command(args: argparse.Namespace) -> int:
    token = os.environ.get(args.token_env)
    if not token:
        raise SystemExit("missing session bearer in environment variable " + args.token_env)
    body = {"legs": args.leg}
    status, response = gateway_session_post("/v1/combos/validate", body, token)
    result: Dict[str, Any] = {"validate": {"http_status": status, "response": response}}
    valid = (
        status == 200
        and isinstance(response, dict)
        and bool((response.get("result") or {}).get("valid"))
    )
    if args.preview and valid:
        preview_body = dict(body)
        preview_body["outcomeSide"] = "OUTCOME_SIDE_" + args.outcome_side
        preview_status, preview = gateway_session_post(
            "/v1/combos/preview", preview_body, token
        )
        result["preview"] = {"http_status": preview_status, "response": preview}
    elif args.preview:
        result["preview"] = {"status": "skipped_validation_not_valid"}
    write_or_print(result, args.output)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    audit = subparsers.add_parser("audit", help="run public census and access checks")
    audit.add_argument("--max-pages", type=int, default=50)
    audit.add_argument("--env-file", help="optional untracked file with Retail API keys")
    audit.add_argument("--output")
    audit.set_defaults(func=audit_command)

    gateway = subparsers.add_parser(
        "gateway-probe", help="session-authenticated validate and optional preview"
    )
    gateway.add_argument("--leg", action="append", required=True, type=parse_leg)
    gateway.add_argument("--preview", action="store_true")
    gateway.add_argument("--outcome-side", choices=("YES", "NO"), default="YES")
    gateway.add_argument("--token-env", default="PMUS_GATEWAY_BEARER_TOKEN")
    gateway.add_argument("--output")
    gateway.set_defaults(func=gateway_probe_command)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
