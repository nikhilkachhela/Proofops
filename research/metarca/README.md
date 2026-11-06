# Research paper: MetaRCA, read, implemented, and adapted to ProofOps

**Paper:** Liang, Chen, Tian, et al. *MetaRCA: A Generalizable Root Cause Analysis Framework for Cloud-Native Systems Powered by Meta Causal Knowledge.* FSE 2026. arXiv:2603.02032.

**What the professor asked for:** research, data, reading, and an outcome to discuss. Not just metrics: what we learned, and how we use or adapt it in our project.

## 1. The reading: the paper in five building blocks

| # | Building block | What MetaRCA does |
|---|---|---|
| 1 | Metadata ontology | Describes systems by **component types** (microservice, database, cache, host), the metrics of each type, and connection patterns (a component *invokes* another; a component runs *on* a host). |
| 2 | LLM bootstrapping | An LLM proposes **type-level cause-and-effect edges**, for example "a database's slowness raises its caller's latency." Every edge starts at a neutral belief of 0.5. |
| 3 | Evidence-driven evolution | Beliefs move up or down with **Bayesian log-odds updates**. Historical fault reports count strongly (λ = 0.5); statistical evidence from data counts weakly (λ = 0.05). Old evidence decays over time. |
| 4 | Online instantiation | During an incident, the type-level graph is copied onto the real anomalous components. Each edge is checked against live data, and weak edges are pruned (below 0.3). |
| 5 | Ranking | Blame is pushed backwards from symptoms to causes along the remaining edges, and the components are ranked. |

**The paper's results:** tested on 252 public and 59 production failures, it finds the faulty service first 66% of the time (versus 38% for the best baseline), and it does so in under a second.

## 2. Paper as code: MetaRCA-lite on our data

`research/metarca/metarca_lite.py` rebuilds all five blocks on our 60 Cloud-OpsBench incidents in Neo4j:

| Block | Our version | Honest simplification |
|---|---|---|
| 1 | Types Microservice / Cache / Host; Invoke = CALLS, On = pod RUNS_ON node | Read directly from our graph |
| 2 | 274 candidate meta-edges, prior 0.5 | Rule-generated instead of LLM-generated |
| 3 | Log-odds updates from our 4 **dev** incidents. Data evidence = onset order (λ 0.05); report evidence = the dev incident's known root cause (λ 0.5) | 4 "reports" instead of 563 |
| 4 | Instantiate on the incident's anomalies; weight = belief × timing plausibility; prune < 0.3 | Timing plausibility from anomaly onsets, not full time-series correlation |
| 5 | Blame back-propagation from the frontend's SLI anomalies | Simplified version of the paper's CCB algorithm |

The learned type-level knowledge is stored in Neo4j as `(:MetaNode)-[:META_CAUSES {belief}]->(:MetaNode)`.

```bash
python research/metarca/metarca_lite.py        # learns on dev, evaluates on test -> research/metarca/results.md
```

To view the learned meta causal graph in Neo4j (database `proofops`):

```
MATCH p = (:MetaNode)-[r:META_CAUSES]->(:MetaNode) WHERE r.belief > 0.6 RETURN p
```

## 3. The outcome

| Measure | Result |
|---|---|
| Incidents MetaRCA can even run on (it needs metric anomalies) | **14 of 60 (23%)** |
| Held-out test incidents with metrics | 10 |
| MetaRCA-lite, correct component at rank 1 | **1/10** |
| MetaRCA-lite, correct component in top 3 | **5/10** |
| ProofOps on the same 10, rank 1 | **5/10** |
| ProofOps top 3 re-ranked by MetaRCA-lite | 1/10 |

**Strongest learned edges (they match how an engineer thinks):**
* a callee's **CPU throttling** raises its caller's **p95 latency** (0.77);
* a callee's **memory** raises its caller's **latency** (0.75).

## 4. What we learned (each backed by the outcome above)

1. **Metrics-only reasoning misses most Kubernetes faults.** Only 23% of our incidents have any metric anomaly. Admission, scheduling, start-up and routing faults show up in events, state and logs instead. This confirms ProofOps' choice to model all signal kinds.
2. **"Came first" is not "caused it."** In all 3 slowdown incidents, a node's network retransmits appear first, so timing-based (data) evidence strengthened host → service edges, and blame landed on the node. MetaRCA counters this with hundreds of expert fault reports. **The method's accuracy depends heavily on a large, private history of reports**, which we cannot reproduce.
3. **Ranking is not proof.** MetaRCA-lite often has the right answer in its top 3 but picks the wrong one first. On the same incidents, the evidence contract picks correctly in 5 of 10. Re-ranking ProofOps with MetaRCA *lowered* accuracy, so we will **not** adopt its ranking directly.
4. **Type-level knowledge is reusable and readable.** The learned meta-edges are what an SRE would say ("CPU throttling downstream raises latency upstream"), and they fit naturally as a small knowledge graph.
5. **Code defects look like performance problems in metrics.** Busy loops and file writes show up as CPU and request-rate changes spread across services. Telling them apart needs logs or code, which is the same limit ProofOps has.

## 5. How we are adapting it into ProofOps

1. **Learned corroboration patterns.** Today a ProofOps contract accepts *any* allowed signal kind as corroboration. Adapted from MetaRCA, corroboration must follow a **learned type-level edge** (for example, callee CPU throttling → caller latency). This targets our "1 in 5 proven verdicts is wrong" limit.
2. **Beliefs instead of yes/no evidence.** Each contract item gets a belief score, updated with log-odds as more incidents are resolved, so a verdict can say "SUPPORTED, confidence 0.8."
3. **Learning from resolved incidents.** Every incident an engineer confirms becomes a "report" that strengthens the patterns. This is MetaRCA's evolution loop, applied to our evidence.

**Extension to related areas:** a meta causal graph over **events and configuration state**, not just metrics. For example: Deployment uses a missing ServiceAccount → ReplicaSet FailedCreate → Service has no endpoints. That covers the 77% of incidents MetaRCA cannot see.

## Files

- `MetaRCA_Research_Slides.pdf`: the 3 slides for class (source: `slides.html`)
- `metarca_lite.py`: the implementation; `results.md` / `results.json`: its output
