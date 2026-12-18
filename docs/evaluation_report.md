# Evaluation report

Generated 2026-12-18T00:46:10 by `python scripts/evaluate.py`.

- Questions: 35 synthetic (developer-labelled; not yet reviewed by an RCM analyst)
- Checks passed: **88/88**
- Deterministic checks: question parsing (payer, plan, state, codes, date), past-fix ranking (expected fix in top 3, never a different CARC), source applicability (payer, plan, date version, licence, quarantine), and caveat notices.

## Failures

None.

## Limits

- Every document, code description and past fix is synthetic. Real payer documents will be harder to retrieve from.
- Passing checks means the right material reached the model and the right caveats were shown. It does not prove the wording of an answer is correct; that needs analyst review.
