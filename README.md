# Sports Combo Alpha Lab

Read-only research into a narrow Polymarket US combo question: does the venue's
redundancy logic and quote engine correctly handle one leg that *logically
implies* another?

## Result as of 2026-08-31

No executable alpha is proven yet. The breakthrough is a much tighter search
and a reproducible one-call falsification test:

- The captured public census contains **1,549 combo-enabled events and 23,515
  combo-enabled markets**.
- It yields **1,363 unambiguous implication probes**: 298 tennis exact-score →
  winner, 810 soccer exact-score → match result, and 255 UFC method → winner.
- The ordinary signed Retail API credential is valid (`portfolio` read: HTTP
  200), but the same credential is not entitled to the beta Combo/RFQ API
  (`combos` and `rfqs` reads: HTTP 403).
- The consumer combo validator is live but requires a signed-in web session
  (HTTP 401 without one).
- A connected, signed-in Chrome session was tested. The web build exposed no
  combo/parlay menu, a combo-eligible dependent outcome opened an ordinary
  single-market ticket, and `/combos` resolved as an expired promo-code slug.
  The browser session therefore could not reach validation or preview.

There is still no honest live combo quote to report. That is an access-blocked
hypothesis, not a trading recommendation. The tracked
[audit artifact](results/audit-2026-08-31.json) and
[signed-in browser test](results/browser-test-2026-08-31.json) record the exact
evidence.

## Why dependent legs are the right probe

If `A` implies `B`, then:

```text
P(A and B) = P(A), not P(A) * P(B)
```

An independence-priced combo would therefore underprice the joint. Polymarket
US exposes a `REDUNDANT` conflict class, so the likely outcome is a clean
rejection. If a pair passes validation, a read-only preview immediately tells us
whether the price engine still adjusts the dependence.

## Reproduce the audit

Python 3.9+ is supported.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[test]'
pytest
python pmus_combo_probe.py audit --output results/latest.json
```

To include signed *read-only* capability checks, point to an untracked env file
or export the two variables shown in [.env.example](.env.example):

```bash
python pmus_combo_probe.py audit \
  --env-file /path/to/private.env \
  --output results/latest.json
```

With a consumer-gateway session bearer, validate a preselected dependent pair.
Add `--preview` only when validation returns `valid: true`:

```bash
export PMUS_GATEWAY_BEARER_TOKEN='...'
python pmus_combo_probe.py gateway-probe \
  --leg astatc-wta-darkas-paubad-2026-08-30-es-2-0:YES \
  --leg aec-wta-darkas-paubad-2026-08-30:YES \
  --preview
```

The code hard-rejects every POST path except `/v1/combos/validate` and
`/v1/combos/preview`. It cannot create an RFQ, accept a quote, or place an order.

## Prior result corrected

The earlier Kalshi combo-maker candidate is **killed**. Its apparent ~2.7¢
markup was residual settlement accounting, while the deterministic markup was
under one tick and fees were roughly eight times larger. This repository does
not carry that stale claim forward.

## Primary references

- [Polymarket US Combo market-maker guide](https://docs.polymarket.us/trader-guide/combos)
- [Polymarket US RFQ API overview](https://docs.polymarket.us/api-reference/rfqs/overview)
- [Polymarket US Create Combo reference](https://docs.polymarket.us/api-reference/combos/create-combo)
- [Polymarket US Search API overview](https://docs.polymarket.us/api-reference/search/overview)

See [the methodology](docs/METHODOLOGY.md) for the falsification rule and the
limits of indicative public prices.
