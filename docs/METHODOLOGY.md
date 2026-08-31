# Methodology

## The testable claim

For two binary legs where event `A` logically implies event `B`, the combo is
not an ordinary parlay:

```text
P(A and B) = P(A)
```

A naive independence engine would instead use `P(A) * P(B)`, which is strictly
smaller whenever `0 < P(B) < 1`. That creates a clean, directionally specified
test: validation should reject the pair as redundant, or the quote should price
the combo near the narrower leg after fees and spread.

The probe generator intentionally uses only relations whose orientation is
recoverable without guessing a spread subject:

- tennis exact match score implies the named player wins;
- soccer numeric exact score implies home win, away win, or draw;
- UFC named fighter and victory method implies that fighter wins.

It excludes football/spread implications and soccer's `Other` score bucket.

## What the public prices can and cannot establish

Search results expose indicative leg prices. They are useful for prioritizing
probes and checking basic logical order, but are not synchronized executable
quotes. The result artifact therefore reports the arithmetic `P(A) - P(A)P(B)`
as an *indicative nesting gap*, never as expected profit.

The decisive observation is the authenticated `validate` result and, only if
valid, the read-only `preview` quote. Neither endpoint places an RFQ or an order.

## Access paths tested

1. Public consumer gateway: combo config and combo-enabled search census.
2. Consumer-session gateway: read-only `POST /v1/combos/validate` and
   `POST /v1/combos/preview`.
3. Signed Retail API: read-only capability checks for the officially documented
   Combo and RFQ APIs.

The repository contains no code for Combo creation, RFQ creation, accepting a
quote, or submitting an order.

## Falsification rule

This is not alpha unless all of the following survive:

1. the venue accepts a logically dependent pair;
2. a live preview materially underprices `P(A and B) = P(A)` after commission;
3. executable single-leg hedges remain available at synchronized prices;
4. repeated quotes show capacity and persistence rather than a one-off glitch.

Any redundancy rejection or correctly adjusted quote kills the thesis cleanly.
