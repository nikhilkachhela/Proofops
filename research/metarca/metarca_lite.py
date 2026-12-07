"""MetaRCA-lite: a bare-bones re-implementation of MetaRCA (Liang et al., FSE 2026) on our Cloud-OpsBench graph.

MetaRCA's idea: learn cause-and-effect knowledge ONCE at the level of component TYPES (a "Meta Causal Graph"),
then reuse it on any incident by instantiating it onto that incident's components and ranking root causes.

Paper element                          | What we implement here (and what we simplify, honestly)
---------------------------------------|----------------------------------------------------------------------
1 Metadata ontology                    | component types (Microservice, Cache, Host), metric families, connection
                                       | patterns Invoke (CALLS) and On (pod RUNS_ON node), all read from our graph
2 LLM bootstrapping of the MCG          | rule-based candidate edges with prior belief 0.5 (stands in for the LLM step)
3 Evidence-driven belief evolution      | log-odds updates from our 4 DEV incidents: "data evidence" (onset order,
                                       | lambda 0.05) and "report evidence" (the dev incident's known root cause plays
                                       | the role of a historical fault report, lambda 0.5). The paper used 563 reports
                                       | and 614 cases; we have 4, so this is a bare-bones version.
4 Online instantiation + pruning        | project MCG edges onto the incident's anomalous components; weight = belief x
                                       | temporal plausibility; prune below 0.3 (the paper's threshold)
5 Ranking (CCB back-propagation)        | push "blame" from symptom anomalies back along cause edges; rank components
Evaluation                              | 10 held-out TEST incidents (answer key used for scoring only), compared with
                                       | ProofOps and a hybrid (ProofOps top 3 re-ranked by MetaRCA-lite)

Writes the learned Meta Causal Graph into Neo4j as (:MetaNode)-[:META_CAUSES {belief}]->(:MetaNode)
and results to research/metarca/results.md.

Usage: .venv/bin/python research/metarca/metarca_lite.py
"""
import json, math, os
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from dotenv import load_dotenv
from neo4j import GraphDatabase

ROOT = Path(__file__).resolve().parents[2]
DB = "proofops"
SLI = {"p50latency", "p90latency", "p95latency", "rps", "success_rate"}          # service-level indicators
RESOURCE = {"cpu", "cpu_cfs", "mem", "network_receive", "network_transmit", "fs_write_bytes"}
HOST = {"cpu", "tcp_retans"}
LAMBDA_DATA, LAMBDA_REPORT, PRUNE, ALPHA, TOL_S = 0.05, 0.5, 0.3, 0.85, 5


def ctype(label, name):
    """Element 1: metadata ontology - component type of an entity."""
    if label == "Node":
        return "Host"
    return "Cache" if "redis" in name else "Microservice"


def logit(p): return math.log(p / (1 - p))
def sig(x): return 1 / (1 + math.exp(-x))


class Incident:
    def __init__(self, drv, cid):
        q = lambda cy: [dict(r) for r in drv.execute_query(cy, c=cid, database_=DB)[0]]
        self.cid = cid
        self.anoms = [dict(a, onset=datetime.fromisoformat(a["onset"]), ctype=ctype(a["label"], a["name"])) for a in q(
            "MATCH (m:MetricAnomaly {case_id:$c})-[:ABOUT]->(t) RETURN m.uid AS id, labels(t)[0] AS label, "
            "t.name AS name, m.metric AS metric, m.onset AS onset")]
        self.calls = {(r["a"], r["b"]) for r in q(
            "MATCH (a:Service {case_id:$c})-[:CALLS]->(b:Service) RETURN a.name AS a, b.name AS b")}
        self.on = {(r["s"], r["n"]) for r in q(
            "MATCH (s:Service {case_id:$c})-[:SELECTS]->(p:Pod)-[:RUNS_ON]->(n:Node) RETURN DISTINCT s.name AS s, n.name AS n")}

    def obj(self, a):
        return f"node/{a['name']}" if a["label"] == "Node" else f"app/{a['name']}"

    def pattern(self, u, v):
        """Element 1: which connection pattern links anomaly u (cause side) to v (effect side), if any."""
        if u["name"] == v["name"] and u["label"] == v["label"]:
            return "Self"
        if u["label"] == "Service" and v["label"] == "Service" and (v["name"], u["name"]) in self.calls:
            return "Invoke"            # v calls u, so u's problem can propagate to v
        if u["label"] == "Node" and v["label"] == "Service" and (v["name"], u["name"]) in self.on:
            return "On"
        return None


def candidate_edges():
    """Element 2: candidate type-level edges with prior 0.5 (stands in for LLM bootstrapping)."""
    E = {}
    for t in ("Microservice", "Cache"):
        for r in RESOURCE:
            for s in SLI:
                E[("Self", t, r, t, s)] = 0.5                   # a resource problem degrades the same component's SLIs
            for r2 in RESOURCE - {r}:
                E[("Self", t, r, t, r2)] = 0.5
    for t in ("Microservice", "Cache"):
        for m in SLI | RESOURCE:
            for s in SLI | {"cpu_cfs"}:
                E[("Invoke", t, m, "Microservice", s)] = 0.5     # a callee's problem shows up in its caller
    for h in HOST:
        for m in SLI | RESOURCE:
            E[("On", "Host", h, "Microservice", m)] = 0.5        # a host problem affects services running on it
    return E


def key(pat, u, v):
    return (pat, u["ctype"], u["metric"], v["ctype"], v["metric"])


def learn(mcg, inc, truth):
    """Element 3: evidence-driven belief evolution (Bayesian log-odds updates) from one dev incident."""
    for u in inc.anoms:
        for v in inc.anoms:
            if u is v:
                continue
            pat = inc.pattern(u, v)
            k = key(pat, u, v) if pat else None
            if k not in mcg:
                continue
            lo = logit(mcg[k])
            lo += LAMBDA_DATA if u["onset"] <= v["onset"] + timedelta(seconds=TOL_S) else -LAMBDA_DATA   # data evidence
            if inc.obj(u) == truth and inc.obj(v) != truth:
                lo += LAMBDA_REPORT                                                                   # report evidence
            mcg[k] = sig(lo)


def diagnose(mcg, inc):
    """Elements 4 + 5: instantiate, prune, and rank by back-propagating blame from symptoms."""
    edges = defaultdict(list)                           # effect id -> [(cause id, weight)]
    for u in inc.anoms:
        for v in inc.anoms:
            if u is v:
                continue
            pat = inc.pattern(u, v)
            b = mcg.get(key(pat, u, v)) if pat else None
            if b is None:
                continue
            plaus = 1.0 if u["onset"] <= v["onset"] + timedelta(seconds=TOL_S) else 0.3
            w = b * plaus
            if w >= PRUNE:
                edges[v["id"]].append((u["id"], w))
    byid = {a["id"]: a for a in inc.anoms}
    sym = [a for a in inc.anoms if a["metric"] in SLI and a["name"] == "frontend"] or \
          [a for a in inc.anoms if a["metric"] in SLI] or inc.anoms
    blame = defaultdict(float)
    frontier = {a["id"]: 1.0 / len(sym) for a in sym}
    for _ in range(20):
        nxt = defaultdict(float)
        for nid, mass in frontier.items():
            causes = edges.get(nid, [])
            if not causes:
                blame[nid] += mass
                continue
            blame[nid] += mass * (1 - ALPHA)
            tot = sum(w for _, w in causes)
            for cid, w in causes:
                nxt[cid] += mass * ALPHA * w / tot
        frontier = nxt
        if not frontier:
            break
    for nid, mass in frontier.items():
        blame[nid] += mass
    comp = defaultdict(float)
    for nid, s in blame.items():
        comp[inc.obj(byid[nid])] = max(comp[inc.obj(byid[nid])], s)
    ranked = sorted(comp, key=comp.get, reverse=True)
    top_metric = max(blame, key=blame.get) if blame else None
    return ranked, (byid[top_metric]["metric"] if top_metric else None), sum(len(v) for v in edges.values())


def main():
    load_dotenv(ROOT / ".env")
    drv = GraphDatabase.driver(os.getenv("NEO4J_URI", "bolt://localhost:7687"),
                               auth=(os.getenv("NEO4J_USER"), os.getenv("NEO4J_PASSWORD")))
    ids = json.loads((ROOT / "data/processed/case_ids.json").read_text())
    sel = json.loads((ROOT / "data/selected_cases.json").read_text())
    idx = {}
    for line in (ROOT / "data/raw/hf/index.jsonl").open():
        if line.strip():
            r = json.loads(line); idx[r["case_key"]] = r
    with_metrics = {r["c"] for r in drv.execute_query(
        "MATCH (m:MetricAnomaly) RETURN DISTINCT m.case_id AS c", database_=DB)[0]}
    dev = sorted(c for c in with_metrics if sel["split"][ids[c]] == "dev")
    test = sorted(c for c in with_metrics if sel["split"][ids[c]] == "test")

    mcg = candidate_edges()
    for c in dev:                                       # learn ONLY from dev incidents (answer key = "past report")
        learn(mcg, Incident(drv, c), idx[ids[c]]["fault_object"])
    changed = {k: v for k, v in mcg.items() if abs(v - 0.5) > 1e-9}

    dx = json.loads((ROOT / "results/diagnoses.json").read_text())
    rows = []
    for c in dev + test:
        inc = Incident(drv, c)
        ranked, metric, n_edges = diagnose(mcg, inc)
        truth = idx[ids[c]]["fault_object"]
        po = dx[c]["proofops"]["obj"] if dx.get(c, {}).get("proofops") else None
        top3 = dx.get(c, {}).get("proofops_top3", [])
        hybrid = max(top3, key=lambda o: (-(ranked.index(o)) if o in ranked else -99, -top3.index(o))) if top3 else None
        rows.append(dict(case=c, split="dev" if c in dev else "test", category=ids[c].split("/")[1],
                         root_cause=idx[ids[c]]["root_cause"], truth=truth, metarca=ranked[0] if ranked else None,
                         metarca_top3=ranked[:3], metarca_metric=metric, local_edges=n_edges, proofops=po,
                         hybrid=hybrid))

    def acc(rs, k):
        return f"{sum(r[k] == r['truth'] for r in rs)}/{len(rs)}"
    t = [r for r in rows if r["split"] == "test"]
    md = ["# MetaRCA-lite on Cloud-OpsBench (Online Boutique)", "",
          f"- Incidents with metric anomalies (MetaRCA is metrics-only): **{len(with_metrics)} of 60**",
          f"- Learned from {len(dev)} dev incidents; {len(changed)} of {len(mcg)} candidate meta-edges changed belief",
          f"- Evaluated on **{len(t)} held-out test incidents**", "",
          "| Approach (test) | Correct component @1 |", "|---|---|",
          f"| MetaRCA-lite | {acc(t, 'metarca')} |",
          f"| MetaRCA-lite @3 | {sum(r['truth'] in r['metarca_top3'] for r in t)}/{len(t)} |",
          f"| ProofOps | {acc(t, 'proofops')} |",
          f"| Hybrid: ProofOps top 3 re-ranked by MetaRCA-lite | {acc(t, 'hybrid')} |", "",
          "| Case | Split | Category | Root cause | Truth | MetaRCA-lite | top metric | ProofOps | Hybrid |",
          "|---|---|---|---|---|---|---|---|---|"]
    md += [f"| {r['case']} | {r['split']} | {r['category']} | {r['root_cause']} | {r['truth']} | {r['metarca']} | "
           f"{r['metarca_metric']} | {r['proofops']} | {r['hybrid']} |" for r in rows]
    md += ["", "## Strongest learned meta-edges (type-level causal knowledge)", "", "| Pattern | Cause | Effect | Belief |", "|---|---|---|---|"]
    md += [f"| {k[0]} | {k[1]}.{k[2]} | {k[3]}.{k[4]} | {v:.2f} |"
           for k, v in sorted(changed.items(), key=lambda kv: -kv[1])[:12]]
    out = ROOT / "research/metarca"
    (out / "results.md").write_text("\n".join(md) + "\n")
    (out / "results.json").write_text(json.dumps({"rows": rows, "learned_edges": dict(sorted((" | ".join(k), v) for k, v in changed.items()))}, indent=2, default=str))

    drv.execute_query("MATCH (n:MetaNode) DETACH DELETE n", database_=DB)
    for (pat, t1, m1, t2, m2), b in changed.items():
        drv.execute_query(
            "MERGE (a:MetaNode {id:$a}) SET a.type=$t1, a.metric=$m1 MERGE (b:MetaNode {id:$b}) SET b.type=$t2, b.metric=$m2 "
            "MERGE (a)-[r:META_CAUSES {pattern:$p}]->(b) SET r.belief=$bel",
            a=f"{t1}.{m1}", b=f"{t2}.{m2}", t1=t1, m1=m1, t2=t2, m2=m2, p=pat, bel=round(b, 3), database_=DB)
    drv.close()
    print("\n".join(md))


if __name__ == "__main__":
    main()
