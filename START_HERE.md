# START HERE

This page gets you from a fresh clone to a running ProofOps demo, and explains what's where. It takes about 30 minutes, most of it installing Neo4j and building the graph.

## 1. What ProofOps is (1 minute)

ProofOps diagnoses failures in Kubernetes systems, and only calls a cause **proven** when an *evidence contract* is satisfied:

1. **It happened first.** The cause existed no later than the first symptom, within a stated time tolerance.
2. **It is connected.** A call path links a symptomatic service to the affected component.
3. **Something else agrees.** A signal of a different kind corroborates it.

All three present means **SUPPORTED**. Anything missing means **PLAUSIBLE**, together with the list of what is missing.

**Neo4j** stores what was observed in each incident and finds the paths. **The OWL ontology + SHACL contracts** decide whether a path counts as proof. **An LLM agent (Gemini)** investigates through read-only tools and may say "proven" only when the contract returns SUPPORTED.

**Data:** Cloud-OpsBench (public, MIT license), 60 real recorded incidents from the Online Boutique app, release v1.0.0. 17 dev cases were used to write the rules; 43 test cases were held out. The answer key is used only by the evaluation scripts.

## 2. Results at a glance

| What | Result | Source |
|---|---|---|
| Graph | 60 incidents, 10,628 nodes, 23,246 relationships; every edge labeled observed / extracted / inferred | `scripts/build_graph.py` |
| Contract engine, 43 test cases | 77% right component (graph-only baseline 23%, symptom-only 9%); 58% fully proven; 80% of proven answers correct | `results/evaluation.md` |
| LLM agent, all 43 test cases | wrong-but-claimed-proven drops from 21% (LLM alone) to 5% (LLM + contract); "proven" answers right 79% → 88%; accuracy 77% → 67% | `results/agent_eval.md` |
| Research paper (MetaRCA, FSE 2026) | Re-implemented as MetaRCA-lite; runs on the 14 of 60 incidents that have metrics | `research/metarca/results.md` |

## 3. Set it up (fresh clone)

You need Python 3.11+, Git, about 1 GB of free disk space, and Neo4j Desktop.

1. **Clone and install:**
   ```bash
   git clone https://github.com/nikhilkachhela/Proofops.git && cd Proofops
   python3 -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   ```
2. **Set up Neo4j.** Install [Neo4j Desktop](https://neo4j.com/download/), create a local instance, set a password and start it. It must listen on `bolt://localhost:7687`. Then:
   ```bash
   cp .env.example .env              # put your Neo4j password in .env (never commit .env)
   python scripts/check_neo4j.py     # should print "[ok] Logged in"
   ```
3. **Download the data** (about 230 MB; it isn't in Git):
   ```bash
   python scripts/download_data.py   # exactly the 60 committed cases + index.jsonl, pinned to release v1.0.0
   ```
   If Hugging Face rate-limits you, the script waits and retries on its own.
4. **Build everything:**
   ```bash
   python scripts/build_graph.py       # 60 incident graphs into database 'proofops' (about 3 min)
   python scripts/build_ontology.py    # OWL + SHACL from the benchmark taxonomy
   python scripts/diagnose.py          # verdicts for every case, written into Neo4j and results/
   python scripts/evaluate.py          # scores -> results/evaluation.md
   python scripts/sparql_queries.py AdmissionFault
   ```
   `build_graph.py` creates the database `proofops` and replaces only the 60 ProofOps cases each time it runs. Creating a named database needs the Enterprise edition, which Neo4j Desktop includes; Neo4j Community Server can't, so use Neo4j Desktop.
5. **Load the saved queries.** In Neo4j Desktop, go to Query, open the saved-queries panel, choose import and pick `neo4j/saved_queries/proofops_saved_queries.csv` (Neo4j Desktop 2 imports CSV only, not `.cypher` files). You get a "ProofOps demo" folder with 16 queries. Select database **proofops** before running them.
6. **Optional: the LLM agent.** Get a free key at https://aistudio.google.com/apikey and add `GEMINI_API_KEY=...` to `.env`. Then:
   ```bash
   python scripts/agent.py diagnose C06                 # proven only if the SHACL contract says SUPPORTED
   python scripts/agent.py diagnose C12                 # right cause, but no corroborating signal: proven = false
   python scripts/agent.py diagnose C12 --no-contract   # the same agent without the contract claims proof
   ```
   The free tier has a daily request limit; if it runs out, the agent switches model. Saved outputs of these three runs are in `docs/demo_backup/`. See `docs/LLM_AGENT.md`.

## 4. A 3-minute tour

1. **Neo4j, query `06_cq2_c06_graph`:** incident C06. A Deployment references a service account that doesn't exist; the same warning appears for other services as start-up noise, and only the graph link separates cause from noise.
2. **Neo4j, query `11_cq5_verdicts_all`:** every case's verdict (SUPPORTED / PLAUSIBLE) and what is missing.
3. **Terminal, `python scripts/agent.py diagnose C06`:** the agent investigates with its own Cypher queries and asks the contract.
4. **Protégé:** open `ontology/proofops.ttl`, start the HermiT reasoner, and see `dx_C06` classified as an `AdmissionFaultDiagnosis`.

## 5. Where everything is

| Path | What's inside |
|---|---|
| `scripts/` | All code: case selection, download, graph build, ontology build, diagnosis engine, evaluation, LLM agent, SPARQL, data profiling |
| `ontology/`, `contracts/` | OWL ontology (open in Protégé) and SHACL contracts |
| `neo4j/saved_queries/` | 16 tested Neo4j queries (one per competency question) as `.cypher` files plus the CSV import |
| `results/` | `evaluation.md`, `per_case.csv`, `diagnoses.json`, `agent_eval.md`, `agent_runs.jsonl` |
| `research/metarca/` | MetaRCA-lite: code, results, slides (research-paper assignment) |
| `docs/` | Data notes, data profile, LLM agent notes, demo backup outputs, final audit |
| `deliverables/decks/` | Midpoint and final slide decks |
| `deliverables/research/` | Final summary (write-up) and the earlier project write-up |
| `deliverables/proposals/` | The submitted proposal, an earlier draft, and the alternatives we considered |
| `prototype/` | Early prototype on hand-written cases (reference only, not used for results) |

## 6. Working on the repo

```bash
git pull                          # always first
git checkout -b my-change         # one branch per piece of work
git add -A && git commit -m "what you did, in one sentence"
git push -u origin my-change      # then open a pull request
```

**Never commit:** `.env` (passwords and keys), `data/raw/` (the dataset) or `.venv/`. The `.gitignore` already blocks these.
