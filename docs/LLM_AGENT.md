# LLM agent layer (GraphRAG + contract-gated agent)

ProofOps' engine is rule-based. This layer adds the **GenAI part** of the course (Activity #4, GraphRAG/agentic):
an LLM that investigates incidents **only through the knowledge graph**, and is allowed to call a root cause
"proven" only when the SHACL evidence contract says SUPPORTED.

> **One line:** the LLM explores, the knowledge graph decides what counts as proof.

## Setup (2 minutes)

1. Get a free Gemini key at https://aistudio.google.com/apikey (Google account, no card).
2. Add it to `.env` (git-ignored): `GEMINI_API_KEY=...`
3. Install the client: `.venv/bin/pip install google-genai`
4. Neo4j must be running with the `proofops` database built (see `START_HERE.md`).

Model: `gemini-3.5-flash-lite` by default (fast, free tier). Override with `PROOFOPS_MODEL=...`.

## Architecture

```
 question / incident report
            |
        Gemini LLM  ── chooses tools, writes queries, explains
            |
   ┌────────┼──────────────────┐
run_cypher  run_sparql      check_contract
(Neo4j,     (OWL ontology   (SHACL contract via the existing engine,
 read-only)  + SHACL shapes)  scripts/diagnose.py: SUPPORTED | PLAUSIBLE + missing | NO_PATTERN)
```

| Tool | What it reads | Guardrail |
|---|---|---|
| `run_cypher` | the incident graph in Neo4j | READ transaction (Neo4j itself rejects writes) + keyword filter; `Diagnosis`/`Evidence`/`MetaNode` (the engine's own answers) are hidden; max 30 rows |
| `run_sparql` | `ontology/proofops.ttl` + `contracts/contracts.shacl.ttl` | query only (rdflib) |
| `check_contract` | the engine's candidates, evidence and pySHACL validation | max 3 checks per incident, so it is a check, not an oracle to brute-force |

**The rule is enforced in code, not just in the prompt.** If the LLM says `proven: true` without a SUPPORTED
contract check on that exact cause and class, the answer is downgraded to `proven: false`.

**No cheating.**
- The agent never sees the benchmark answer key, the case folder names or the engine's verdicts.
- The few-shot example queries in the prompt use dev cases only (C03, C06, C08, C09).
- The answer key is read only by `evaluate_agent.py`, after the agent has answered.
- Engine answers are filtered from query **results** as well as blocked by name (added 2026-12-06): any row containing a `Diagnosis`/`Evidence`/`MetaNode` node or relationship, an engine-only property, or a verdict string is withheld, because those nodes also carry `case_id`. The recorded evaluation runs predate this fix; an audit of all 379 tool calls found that no verdict was ever returned to the agent, so the results stand.

## Demo commands

```bash
# 1. GraphRAG: plain question -> Cypher -> grounded answer (tool calls print live)
.venv/bin/python scripts/agent.py ask "In case C06, why are pods for currencyservice not being created?"

# 2. Contract-gated agent: proposes a cause, checks the contract, says 'proven' only if SUPPORTED
.venv/bin/python scripts/agent.py diagnose C06          # SUPPORTED -> proven: true
.venv/bin/python scripts/agent.py diagnose C12          # PLAUSIBLE -> proven: false, lists what is missing

# 3. Same agent without the contract (the comparison condition)
.venv/bin/python scripts/agent.py diagnose C12 --no-contract

# 4. Experiment on the 43 held-out test cases (cached; rerun resumes)
.venv/bin/python scripts/evaluate_agent.py
```

**C12 makes a good live example.**
1. The contract returns PLAUSIBLE: the missing service account is found, but there is no corroborating signal.
2. The agent tries relabelling the cause, first as a StartupFault and then as an InfrastructureFault, hoping one passes.
3. The contract answers NO_PATTERN each time, because the graph has no such observation.
4. The agent reports `proven: false, missing: [CorroboratingSignal]`.

So the LLM cannot talk its way to "proven".

## Experiment

The research question from the midpoint deck is: *can evidence contracts make an AI agent prove its diagnosis
without losing accuracy?*

| Condition | Tools | Who decides "proven" |
|---|---|---|
| LLM agent alone | run_cypher, run_sparql | the LLM itself |
| LLM agent + contract | + check_contract | the SHACL contract (SUPPORTED only) |
| ProofOps engine | rules, no LLM | the SHACL contract |

**Metrics:**
- accuracy@1 and class accuracy;
- how often each condition claims "proven", and how often a "proven" answer is correct;
- **wrong but claimed proven**, the number that matters most for on-call trust;
- correct but not proven;
- tool calls and time per case;
- faithfulness (LLM-as-judge, 1–5): are the explanation's claims backed by the tool outputs the agent saw?

**Results:** all 43 held-out test cases under both conditions, 86 runs, one model (gemini-3.5-flash-lite) throughout.
The free-tier daily limit paused the run at 18 cases before the Dec 7 presentation (the slides show those numbers);
it was completed on Dec 10. Full table: [`results/agent_eval.md`](../results/agent_eval.md); every run,
with its tool trace, is in `results/agent_runs.jsonl`.

| Metric (43 test cases) | LLM alone | LLM + contract | Rules engine |
|---|---|---|---|
| Right component, first answer | 77% (33/43) | 67% (29/43) | 77% (33/43) |
| Claims "proven" | 98% (42/43) | 40% (17/43) | 58% (25/43) |
| **Wrong but claimed proven** | **21% (9)** | **5% (2)** | 12% (5) |
| "Proven" answers that are right | 79% (33/42) | 88% (15/17) | 80% (20/25) |
| Faithfulness (LLM judge, 1-5) | 4.77 | 4.91 | n/a |

The contract cut wrong-but-proven answers from 9 to 2, and with it a "proven" answer is right 88% of the time,
more often than the rules engine alone.

The cost was four cases of accuracy. The two conditions disagree on 10 cases: the contract fixed 3 (C15, C35, C53)
and lost 7 (C14, C24, C30, C47, C49, C54, C55). In 6 of the 7 losses the true cause has no rule pattern, so every
contract check returned NO_PATTERN and the agent moved away from the right answer; in C14 it made no contract check.
The contract can only certify what the rules can observe.

One run (C53, with contract) first failed because the LLM called a tool that does not exist (`check_sparql`);
it was rerun and the rerun is the one scored.

To rerun missing or failed cases: `.venv/bin/python scripts/evaluate_agent.py` (it resumes from the cache).
To re-score without calling the LLM: `--score-only`.

## Limits (say them before someone asks)
- It is one free, small model (flash-lite), with temperature 0 and one run per case. Answers can still vary a little between runs.
- The LLM-as-judge uses the same model that wrote the answers. It is a sanity check, not an independent grader.
- `check_contract` reuses the engine's candidate patterns. The agent can only prove causes the rules can
  observe, so it inherits the engine's blind spots (for example, few metric signals).
- In the demo, when one model's free-tier daily limit is used up, the agent switches to
  the next model automatically (`gemini-3.1-flash-lite`, then `gemini-2.5-flash-lite`). The evaluation turns this off and stops instead, so all its runs use one model. Saved demo runs are in
  `docs/demo_backup/`.
