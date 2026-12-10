# LLM agent evaluation (gemini-3.5-flash-lite, 43 of 43 held-out test cases)

Scored: the 43 test cases completed under both conditions.

Same model and graph tools in both LLM conditions; the only difference is the SHACL contract tool and the rule that 'proven' requires SUPPORTED. Answer key used for scoring only.

| Metric | LLM agent alone | LLM agent + contract | ProofOps engine (rules) |
|---|---|---|---|
| cases | 43 | 43 | 43 |
| accuracy@1 | 77% (33/43) | 67% (29/43) | 77% (33/43) |
| class accuracy | 67% (29/43) | 60% (26/43) | 72% (31/43) |
| claims proven | 98% (42/43) | 40% (17/43) | 58% (25/43) |
| proven AND correct (precision of 'proven') | 79% (33/42) | 88% (15/17) | 80% (20/25) |
| WRONG but claimed proven | 21% (9/43) | 5% (2/43) | 12% (5/43) |
| correct but not proven | 0% (0/43) | 33% (14/43) | 30% (13/43) |
| no answer / error | 0% (0/43) | 0% (0/43) | 0% (0/43) |
| avg tool calls | 13.4 | 12.8 | 0.0 |
| avg seconds | 59.4 | 50.2 | 0.0 |
| faithfulness (LLM judge, 1-5) | 4.77 (n=43) | 4.91 (n=43) | n/a |

## Accuracy@1 by category

| Category | LLM alone | LLM + contract |
|---|---|---|
| admission | 100% (4/4) | 75% (3/4) |
| codedefect | 33% (3/9) | 33% (3/9) |
| infrastructure | 67% (2/3) | 67% (2/3) |
| performance | 100% (1/1) | 0% (0/1) |
| runtime | 100% (3/3) | 100% (3/3) |
| scheduling | 93% (13/14) | 86% (12/14) |
| service | 33% (1/3) | 33% (1/3) |
| startup | 100% (6/6) | 83% (5/6) |
