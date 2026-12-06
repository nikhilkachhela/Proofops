# START HERE (for Divesh)

Welcome to the ProofOps repo. This page gets you from zero to running everything, and explains what's where.

## 1. What ProofOps is (1 minute)

ProofOps diagnoses failures in Kubernetes systems, and only calls a cause **proven** when an *evidence contract* is satisfied:

1. **It happened first.** The cause existed no later than the first symptom, within a time tolerance.
2. **It is connected.** A call path links a symptomatic service to the affected component.
3. **Something else agrees.** A signal of a different kind corroborates it.

All three present means **SUPPORTED**. Anything missing means **PLAUSIBLE**, together with the list of what is missing.

**Neo4j** stores what was observed in each incident and finds the paths. **The OWL ontology + SHACL contracts** decide whether a path counts as proof.

**Data:** Cloud-OpsBench (public, MIT license), 60 real recorded incidents from the Online Boutique app.

## 2. Where we are (as of November 3, 2026)

| Done | Result |
|---|---|
| 60 incidents in Neo4j | 10,628 nodes, 23,246 relationships; every edge labeled observed / extracted / inferred |
| Ontology + SHACL contracts | Generated from the benchmark's taxonomy: 8 fault classes, 48 root causes |
| Diagnosis engine (`scripts/diagnose.py`) | Writes 151 diagnoses and 262 evidence items back into Neo4j |
| Evaluation on 43 held-out cases | ProofOps 77% correct component vs 23% graph-only vs 9% symptom-only; 72% correct fault class |

The details are in `README.md` and `results/evaluation.md`.

**Professor feedback at the midpoint (October 28):** "show real work and real progress." The work above is the answer to that. **Next class: November 4.**

## 3. Where everything is

| Folder | What's inside |
|---|---|
| `deliverables/decks/` | Slide decks and presenter notes (midpoint deck, progress deck, presenter guide) |
| `deliverables/proposals/` | Our submitted proposal, an earlier draft, and the alternatives we considered (CleanSport, EligibleXI, CloudBlast) |
| `deliverables/research/` | A **project write-up** in research-paper format. Note: this is *not* the research-paper assignment (see section 6) |
| `deliverables/web/` | Data and schema sheet; MetaRCA paper presentation (open the `.html` in a browser) |
| `scripts/` | All code: case selection, graph build, ontology build, diagnosis, evaluation, SPARQL, data profiling |
| `ontology/`, `contracts/` | OWL ontology (open in Protégé) and SHACL contracts |
| `neo4j/saved_queries/` | 15 tested Neo4j queries used in the demos (one per competency question) |
| `results/` | `evaluation.md`, `per_case.csv`, `diagnoses.json` |
| `docs/` | Data notes, data profile, how the first 10 cases were chosen |
| `prototype/` | Early prototype on hand-written cases (reference only) |

## 4. Set it up on your machine (about 30 minutes)

1. **Clone the repo.** Accept the GitHub invite first, then:
   ```bash
   git clone https://github.com/nikhilkachhela/Proofops.git && cd Proofops
   python3 -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   ```
2. **Set up Neo4j.** Install Neo4j Desktop, create a local instance, set a password and start it. Then:
   ```bash
   cp .env.example .env      # put your Neo4j password in .env (never commit .env)
   ```
3. **Download the data** (about 200 MB; it isn't in Git):
   ```bash
   python scripts/download_data.py    # downloads exactly the 60 committed cases + index.jsonl
   ```
4. **Build everything:**
   ```bash
   python scripts/build_graph.py       # 60 incident graphs into database 'proofops' (about 3 min)
   python scripts/build_ontology.py    # OWL + SHACL from the taxonomy
   python scripts/diagnose.py          # verdicts for every case, written into Neo4j
   python scripts/evaluate.py          # scores -> results/evaluation.md
   python scripts/sparql_queries.py AdmissionFault
   ```
5. **Load the saved queries.** In Neo4j Desktop, go to Query, open the saved-queries panel, choose import and pick `neo4j/saved_queries/proofops_saved_queries.csv` (Neo4j Desktop 2 imports CSV only, not `.cypher` files). Select database **proofops** before running them.
6. **Optional: the LLM agent.** Get a free key at https://aistudio.google.com/apikey, add `GEMINI_API_KEY=...` to `.env`, then `python scripts/agent.py diagnose C06`. See `docs/LLM_AGENT.md`.

## 5. How we work together in Git

```bash
git pull                     # ALWAYS first, before you start
git checkout -b research-paper    # one branch per piece of work
# ... work ...
git add -A && git commit -m "what you did, in one sentence"
git push -u origin research-paper # then open a Pull Request on GitHub, or tell Nikhil to merge
```

**Never commit:** `.env` (passwords), `data/raw/` (the dataset) or `.venv/`. The `.gitignore` already blocks these.

## 6. What you own next: the research-paper assignment

**The assignment** (from the syllabus and TA Sai): pick an *existing* published paper related to our project, **implement it practically**, show its weaknesses **with evidence**, and explain how every number in it is computed. The presentation is in Week 13. The professor cares about *why* and *how*, not just the output.

**Proposed paper:** *Cloud-OpsBench: A Reproducible Benchmark for Agentic Root Cause Analysis in Cloud Systems* (arXiv:2603.00468). It uses the same data as ProofOps. The code, agents and evaluator are at github.com/LLM4Ops/Cloud-OpsBench. Confirm the choice with the professor first; the fallback is MetaRCA (FSE 2026).

**Plan:**
1. Read the paper's sections 1–4. Write down how each metric is defined.
2. Clone their repo. Run their baseline agent on **5 cases** with a cheap model, and record the cost and time.
3. Run it on our **43 test cases** and compute their metrics yourself.
4. Count the cases where their agent's answer is **right but not proven** (incomplete evidence). That's the drawback to show.
5. Compare with ProofOps on the same cases (`results/per_case.csv`).

**Questions to ask the professor first:**
* Is a benchmark paper acceptable, or must it be a knowledge-graph paper?
* How much reproduction is enough?
* Written report, demo, or both?
