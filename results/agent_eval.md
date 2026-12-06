# LLM agent evaluation (gemini-3.5-flash-lite, 18 of 43 held-out test cases)

Scored: the 18 test cases completed under both conditions (the free-tier daily request limit of the model stopped the run).

Same model and graph tools in both LLM conditions; the only difference is the SHACL contract tool and the rule that 'proven' requires SUPPORTED. Answer key used for scoring only.

| Metric | LLM agent alone | LLM agent + contract | ProofOps engine (rules) |
|---|---|---|---|
| cases | 18 | 18 | 18 |
| accuracy@1 | 61% (11/18) | 50% (9/18) | 61% (11/18) |
| class accuracy | 50% (9/18) | 39% (7/18) | 39% (7/18) |
| claims proven | 94% (17/18) | 44% (8/18) | 72% (13/18) |
| proven AND correct (precision of 'proven') | 65% (11/17) | 75% (6/8) | 69% (9/13) |
| WRONG but claimed proven | 33% (6/18) | 11% (2/18) | 22% (4/18) |
| correct but not proven | 0% (0/18) | 17% (3/18) | 11% (2/18) |
| no answer / error | 0% (0/18) | 0% (0/18) | 0% (0/18) |
| avg tool calls | 10.0 | 10.3 | 0.0 |
| avg seconds | 32.5 | 38.2 | 0.0 |
| faithfulness (LLM judge, 1-5) | 4.89 (n=18) | 4.89 (n=18) | n/a |

## Accuracy@1 by category

| Category | LLM alone | LLM + contract |
|---|---|---|
| admission | 100% (4/4) | 75% (3/4) |
| codedefect | 33% (3/9) | 33% (3/9) |
| infrastructure | 67% (2/3) | 67% (2/3) |
| performance | 100% (1/1) | 0% (0/1) |
| runtime | 100% (1/1) | 100% (1/1) |
