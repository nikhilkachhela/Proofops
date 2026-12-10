"""ProofOps agent: an LLM (Gemini) that investigates incidents through the knowledge graph.

The LLM never sees raw files or the answer key. It can only use three tools:
  run_cypher      read-only Cypher over the Neo4j incident graph (observed facts)
  run_sparql      SPARQL over the OWL ontology (fault classes and what evidence they require)
  check_contract  the SHACL evidence contract, via the existing diagnosis engine (scripts/diagnose.py)

Two modes:
  ask       GraphRAG: a plain-English question -> Cypher -> answer grounded in the rows returned
  diagnose  agent investigates one incident and proposes a root cause. With the contract (default) it may call
            the cause "proven" ONLY if check_contract returns SUPPORTED; with --no-contract it is a plain LLM agent
            that decides for itself (the comparison condition in scripts/evaluate_agent.py).

Guardrails: Cypher runs in a READ transaction (Neo4j rejects writes) and may not touch ProofOps' own answers
(Diagnosis / Evidence / MetaNode), so the agent cannot copy the engine's verdict.

Usage:
  .venv/bin/python scripts/agent.py ask "Which pods are not running in case C08?"
  .venv/bin/python scripts/agent.py diagnose C06
  .venv/bin/python scripts/agent.py diagnose C06 --no-contract
Needs GEMINI_API_KEY in .env (free key: https://aistudio.google.com/apikey). Model: PROOFOPS_MODEL (default below).
"""
import json, logging, os, re, sys, time
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types

# The library prints a style notice ("Direct use of automatic function calling ... not recommended")
# on every run. It is not an error; hide only that message so the demo output stays readable.
logging.getLogger("google_genai.models").addFilter(
    lambda rec: "automatic function calling" not in rec.getMessage())
# Same for "non-text parts in the response": printed when the model wants one more tool call after our
# limit; agent.diagnose() then asks it for the final JSON, so nothing is lost.
logging.getLogger("google_genai.types").addFilter(
    lambda rec: "non-text parts in the response" not in rec.getMessage())
from neo4j import GraphDatabase, RoutingControl
from neo4j.graph import Node as GraphNode, Path as GraphPath, Relationship as GraphRel

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import diagnose as engine  # noqa: E402  (reuses the engine: Case, symptoms, candidates, evidence, contract)

load_dotenv(ROOT / ".env")
MODEL = os.getenv("PROOFOPS_MODEL", "gemini-3.5-flash-lite")
# The free tier has a daily request limit per model. If the day's quota is used up, switch to the next model at once.
FALLBACKS = [m for m in ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-2.5-flash-lite") if m != MODEL]
DB = "proofops"
MAX_ROWS, MAX_CHARS, MAX_CONTRACT_CHECKS = 30, 6000, 3
FAULT_CLASSES = list(engine.ALLOWED)

WRITE = re.compile(r"\b(CREATE|MERGE|DELETE|DETACH|SET|REMOVE|DROP|FOREACH|LOAD\s+CSV|CALL\s*\{|CALL\s+(?!db\.schema\.)[\w.]+)\b", re.I)
HIDDEN = re.compile(r"\b(Diagnosis|Evidence|MetaNode|ABOUT_CAUSE|HAS_EVIDENCE|DERIVED_FROM|META_CAUSES)\b")
# The query check above only catches queries that NAME the engine's nodes. Engine nodes also carry case_id, so
# e.g. MATCH (n {case_id:'C06'}) RETURN n would still reach them. Second layer: filter the RESULTS (_engine_value).
ENGINE_LABELS = {"Diagnosis", "Evidence", "MetaNode"}
ENGINE_RELS = {"ABOUT_CAUSE", "HAS_EVIDENCE", "DERIVED_FROM", "META_CAUSES"}
ENGINE_PROPS = {"cause_object", "cause_kind", "fault_class"}   # property keys only engine nodes have
ENGINE_STRINGS = ENGINE_LABELS | ENGINE_RELS | {"SUPPORTED", "PLAUSIBLE", "NO_PATTERN",
                                                "TemporalPrecedence", "DependencyPath", "CorroboratingSignal"}
ENGINE_PROP_ACCESS = re.compile(r"\.\s*(cause_object|cause_kind|fault_class|why|detail|kind|rank|missing)\b"
                                r"|\[\s*['\"](cause_object|cause_kind|fault_class|why|detail|kind|rank|missing)['\"]\s*\]")

SCHEMA = """Neo4j database 'proofops'. One sub-graph per incident; EVERY node has case_id (e.g. 'C06'): always filter on it.
Nodes (key properties):
  Case(case_id, query = the incident report, snapshot_time)
  Service(name, cluster_ip, ports, target_port, selector, has_endpoints, endpoints, created_approx)
  Deployment(name, replicas, ready, available, created)   ReplicaSet(name, desired, current, ready)
  Pod(name, status, ready e.g. '1/1', restarts, start_time, ip)   Node(name, status, roles)
  ServiceAccount(name, exists: false means it is referenced but missing)   ConfigMap(name)   Namespace(name)
  Event(type 'Warning'|'Normal', reason, message, count, first_seen_approx, last_seen_approx, time_uncertainty_s)
  LogSignal(service, sample, count, first_seen, last_seen)   -- a group of similar error lines from one service
  Alert(name, status, start, end)   MetricAnomaly(metric, entity, change_pct, baseline, peak, onset)
Relationships:
  (Deployment)-[:OWNS]->(ReplicaSet)-[:OWNS]->(Pod)-[:RUNS_ON]->(Node)
  (Service)-[:SELECTS]->(Deployment|Pod)   (Service)-[:CALLS]->(Service)   (Pod)-[:MOUNTS]->(ConfigMap)
  (Deployment|Pod)-[:USES_ACCOUNT]->(ServiceAccount)
  (Event)-[:ABOUT]->(Pod|ReplicaSet|Deployment|Node)   (Alert|MetricAnomaly)-[:ABOUT]->(Service|Node)
  (LogSignal)-[:EMITTED_BY]->(Service)  the service that logged it;  (LogSignal)-[:ABOUT]->(Service)  the service it names
  (any)-[:IN_CASE]->(Case)
Times are ISO-8601 strings: compare with datetime(x.first_seen).

Ontology + contracts (for run_sparql, prefix po:): po:Fault has 8 subclasses (po:AdmissionFault ... po:CodeDefect), each
with skos:definition and root-cause subclasses po:rc_* (skos:prefLabel). SHACL shapes po:<Class>Contract
(sh:targetClass po:<Class>Diagnosis) list allowed corroborating signal kinds via sh:property/sh:in (an RDF list:
use sh:in/rdf:rest*/rdf:first). po:DiagnosisContract requires TemporalPrecedence, DependencyPath, CorroboratingSignal."""

FEW_SHOT = """Example queries:
// pods that are not healthy
MATCH (p:Pod {case_id:'C08'}) WHERE p.status <> 'Running' OR p.restarts <> '0' RETURN p.name, p.status, p.ready, p.restarts
// warning events, most frequent first
MATCH (e:Event {case_id:'C06', type:'Warning'})-[:ABOUT]->(r) RETURN e.reason, labels(r)[0] AS on, r.name, e.count, left(e.message,150) ORDER BY e.count DESC
// deployments using a service account that does not exist
MATCH p=(d:Deployment {case_id:'C06'})-[:USES_ACCOUNT]->(sa:ServiceAccount) WHERE sa.exists = false RETURN d.name, sa.name
// services with no endpoints
MATCH (s:Service {case_id:'C03'}) WHERE s.has_endpoints = false RETURN s.name, s.selector
// error logs: who logged them and which service they name
MATCH (l:LogSignal {case_id:'C03'}) OPTIONAL MATCH (l)-[:ABOUT]->(t:Service) RETURN l.service, t.name AS about, l.count, left(l.sample,150) ORDER BY l.count DESC
// which anomaly started first
MATCH (m:MetricAnomaly {case_id:'C09'})-[:ABOUT]->(x) RETURN x.name, m.metric, m.change_pct, m.onset ORDER BY m.onset
// dependency path between two services
MATCH p=shortestPath((a:Service {case_id:'C03', name:'frontend'})-[:CALLS*..4]->(b:Service {case_id:'C03', name:'shippingservice'})) RETURN [n IN nodes(p) | n.name]"""

_drv, _trace, _checks = None, [], {"n": 0}


def driver():
    global _drv
    if _drv is None:
        _drv = GraphDatabase.driver(os.getenv("NEO4J_URI", "bolt://localhost:7687"),
                                    auth=(os.getenv("NEO4J_USER"), os.getenv("NEO4J_PASSWORD")),
                                    notifications_min_severity="OFF")
    return _drv


def _engine_value(v):
    """True if a returned value is, or contains, one of the engine's own answers."""
    if isinstance(v, GraphNode):
        return bool(ENGINE_LABELS & set(v.labels))
    if isinstance(v, GraphRel):
        return v.type in ENGINE_RELS or any(_engine_value(n) for n in v.nodes if n is not None)
    if isinstance(v, GraphPath):
        return any(_engine_value(x) for x in list(v.nodes) + list(v.relationships))
    if isinstance(v, dict):
        return bool(ENGINE_PROPS & set(v)) or any(_engine_value(x) for x in v.values())
    if isinstance(v, (list, tuple)):
        return any(_engine_value(x) for x in v)
    return isinstance(v, str) and v in ENGINE_STRINGS


def _short(rows):
    text = json.dumps(rows, default=str)
    return text if len(text) <= MAX_CHARS else text[:MAX_CHARS] + " ...[truncated]"


VERBOSE = os.getenv("PROOFOPS_VERBOSE", "1") == "1"


def _log(name, arg, out):
    _trace.append((name, arg, out))
    if VERBOSE:   # live view of what the agent is doing (useful in a demo)
        print(f"\n[{len(_trace)}] {name}: {' '.join(arg.split())[:400]}\n    -> {out[:300]}{'...' if len(out) > 300 else ''}", flush=True)


# ---------------------------------------------------------------- tools the LLM can call
def run_cypher(query: str) -> str:
    """Run a READ-ONLY Cypher query on the Neo4j incident graph and return up to 30 rows as JSON.
    Always filter nodes by case_id. Return specific properties, not whole nodes."""
    q = query.strip().rstrip(";")
    if WRITE.search(q):
        out = "REFUSED: read-only. Writes and procedure calls are not allowed."
    elif HIDDEN.search(q) or ENGINE_PROP_ACCESS.search(q):
        out = "REFUSED: Diagnosis/Evidence/MetaNode are the engine's own answers and are hidden from the agent."
    else:
        try:
            recs = driver().execute_query(q, database_=DB, routing_=RoutingControl.READ)[0]
            kept = [r for r in recs if not any(_engine_value(v) for v in r.values())]
            hidden = len(recs) - len(kept)
            rows = [r.data() for r in kept[:MAX_ROWS]]
            out = _short(rows) + (f"  ({len(kept)} rows, first {MAX_ROWS} shown)" if len(kept) > MAX_ROWS else "")
            if hidden:
                out += f"  ({hidden} row(s) withheld: they contain the engine's own answers)"
            if not kept:
                out += "  (0 rows: check label, property and relationship names against the schema)"
        except Exception as e:                       # the error goes back to the LLM so it can fix its own query
            out = f"ERROR: {type(e).__name__}: {str(e)[:400]}"
    _log("run_cypher", q, out)
    return out


def run_sparql(query: str) -> str:
    """Run a SPARQL SELECT query on the ProofOps OWL ontology (prefix po: <https://example.org/proofops#>,
    plus rdfs, owl, skos). Use it to look up fault classes, their subclasses and required evidence."""
    pre = ("PREFIX po: <https://example.org/proofops#> PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#> "
           "PREFIX owl: <http://www.w3.org/2002/07/owl#> PREFIX skos: <http://www.w3.org/2004/02/skos/core#> "
           "PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> PREFIX sh: <http://www.w3.org/ns/shacl#> ")
    try:
        res = (engine.ONTO + engine.SHAPES).query(pre + query)
        rows = [{str(k): str(v) for k, v in zip(res.vars, r)} for r in list(res)[:MAX_ROWS]]
        out = _short(rows)
    except Exception as e:
        out = f"ERROR: {type(e).__name__}: {str(e)[:400]}"
    _log("run_sparql", query, out)
    return out


def check_contract(case_id: str, cause_object: str, fault_class: str) -> str:
    """Check a proposed root cause against its SHACL evidence contract.
    cause_object: 'app/<service>', 'node/<node>' or 'namespace/<namespace>'.
    fault_class: one of AdmissionFault, SchedulingFault, StartupFault, RuntimeFault, ServiceRoutingFault,
    PerformanceFault, InfrastructureFault, CodeDefect.
    Returns SUPPORTED (all evidence present, with sources) or PLAUSIBLE plus the missing evidence,
    or NO_PATTERN if the graph shows no observation of that kind of fault on that object. Limited to 3 checks."""
    _checks["n"] += 1
    if _checks["n"] > MAX_CONTRACT_CHECKS:
        out = {"status": "LIMIT", "note": "contract check limit reached; give your final answer"}
    elif fault_class not in FAULT_CLASSES:
        out = {"status": "ERROR", "note": f"unknown fault_class; use one of {FAULT_CLASSES}"}
    else:
        c = engine.Case(driver(), case_id)
        onset, sym = engine.symptoms(c)
        cand = next((x for x in engine.candidates(c) if x["obj"] == cause_object and x["cls"] == fault_class), None)
        if cand is None:
            out = {"status": "NO_PATTERN", "note": f"the graph has no observation showing a {fault_class} on {cause_object}"}
        else:
            ev = engine.evidence(c, cand, onset, sym)
            status, missing = engine.contract(cand, ev)
            out = {"status": status, "missing": missing, "observed": cand["why"],
                   "evidence": [{"type": e["type"], "detail": e["detail"][:200], "source": e["src"][:3]} for e in ev]}
    text = json.dumps(out, default=str)
    _log("check_contract", f"{case_id} {cause_object} {fault_class}", text)
    return text


# ---------------------------------------------------------------- the LLM loop
_client = None


def client():
    global _client
    if _client is None:
        key = os.getenv("GEMINI_API_KEY")
        if not key:
            sys.exit("GEMINI_API_KEY is not set in .env")
        _client = genai.Client(api_key=key, http_options=types.HttpOptions(
            timeout=120_000, retry_options=types.HttpRetryOptions(
                attempts=4, initial_delay=5, max_delay=30, http_status_codes=[408, 500, 502, 503, 504])))
    return _client


def _gen(**kw):
    """generate_content with quota handling: per-minute limit -> wait and retry; daily limit -> next model."""
    global MODEL
    for attempt in range(6):
        try:
            return client().models.generate_content(model=MODEL, **kw)
        except genai.errors.ClientError as e:
            if e.code != 429:
                raise
            if "PerDay" in str(e):
                if not FALLBACKS:        # no model left to switch to (evaluate_agent.py clears the list on purpose)
                    raise RuntimeError(f"Gemini daily quota exhausted for {MODEL}")
                old, MODEL = MODEL, FALLBACKS.pop(0)
                print(f"  (daily free quota used up for {old}; switching to {MODEL})", flush=True)
            else:
                time.sleep(20 * (attempt + 1))
    raise RuntimeError("Gemini quota exhausted")


def run_llm(system, prompt, tools, max_calls=15):
    _trace.clear(); _checks["n"] = 0
    cfg = types.GenerateContentConfig(
        system_instruction=system, tools=tools, temperature=0,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(maximum_remote_calls=max_calls))
    t = time.time()
    resp = _gen(contents=prompt, config=cfg)
    text = resp.text or ""
    if not text.strip():                       # ran out of tool calls before answering: ask once more without tools
        resp = _gen(
            contents=prompt + "\n\nTool budget is used up. Findings so far:\n" +
            "\n".join(f"{n}: {a}\n-> {o[:800]}" for n, a, o in _trace) + "\nGive your final answer now.",
            config=types.GenerateContentConfig(system_instruction=system, temperature=0))
        text = resp.text or ""
    return text, list(_trace), time.time() - t


def ask(question):
    system = ("You answer questions about Kubernetes incidents using ONLY the knowledge graph. Use run_cypher (and "
              "run_sparql for ontology questions). If a query errors, read the error and fix the query. Answer only "
              "from the rows returned; if the graph does not contain the answer, say so. Keep answers short and name "
              "the nodes you relied on.\n\n" + SCHEMA + "\n\n" + FEW_SHOT)
    return run_llm(system, question, [run_cypher, run_sparql])


def diagnose(case_id, use_contract=True):
    rec = driver().execute_query("MATCH (c:Case {case_id:$c}) RETURN c.query AS q", c=case_id, database_=DB)[0]
    if not rec:
        sys.exit(f"no case {case_id} in the graph")
    rules = ("Before your final answer you MUST call check_contract on your proposed cause. Set \"proven\": true "
             "ONLY if it returned SUPPORTED. If it returned PLAUSIBLE, look for the missing evidence or test another "
             "hypothesis (at most 3 checks in total); if still not SUPPORTED, answer with \"proven\": false and list "
             "what is missing." if use_contract else
             "Set \"proven\": true if you are confident the evidence you found proves the root cause.")
    system = (f"You are an SRE agent diagnosing incident {case_id} in the Online Boutique microservice app on "
              "Kubernetes. Investigate with run_cypher (always filter case_id) and run_sparql. Separate causes from "
              "symptoms: a frontend error or a slow caller is usually a symptom; look for what broke upstream "
              "(missing objects, failing pods, warning events still firing, services without endpoints, resource "
              "anomalies). Name the root-cause object as 'app/<service>', 'node/<node>' or 'namespace/<namespace>'.\n"
              f"Fault classes: {', '.join(FAULT_CLASSES)}.\n" + rules + "\n\nEnd with ONLY a JSON object:\n"
              '{"cause_object": "...", "fault_class": "...", "proven": true|false, "missing": [...], '
              '"explanation": "2-3 sentences citing the graph facts"}\n\n' + SCHEMA + "\n\n" + FEW_SHOT)
    tools = [run_cypher, run_sparql] + ([check_contract] if use_contract else [])
    text, trace, secs = run_llm(system, f"Incident {case_id}. Report: \"{rec[0]['q']}\". What is the root cause?", tools)
    answer = _parse(text)
    if not answer.get("cause_object"):   # finished without the JSON: ask once for it, from what it already found
        r = _gen(
            config=types.GenerateContentConfig(system_instruction=system, temperature=0),
            contents=f"Incident {case_id}. Your investigation:\n" + "\n".join(f"{n}: {a}\n-> {o[:800]}" for n, a, o in trace)
            + f"\n\nYour notes: {text[:1500]}\n\nReturn ONLY the final JSON object.")
        answer = _parse(r.text or "")
    if use_contract:   # enforce the rule in code too: "proven" requires a SUPPORTED contract check on that exact cause
        ok = any(n == "check_contract" and a == f"{case_id} {answer.get('cause_object')} {answer.get('fault_class')}"
                 and '"status": "SUPPORTED"' in o for n, a, o in trace)
        if answer.get("proven") and not ok:
            answer["proven"], answer["note"] = False, "downgraded: no SUPPORTED contract check for this exact cause"
        if not answer.get("proven"):     # report what the contract said is missing for this cause (not the LLM's guess)
            for n, a, o in reversed(trace):
                if n == "check_contract" and a == f"{case_id} {answer.get('cause_object')} {answer.get('fault_class')}":
                    res = json.loads(o)
                    answer["contract_status"], answer["missing"] = res.get("status"), res.get("missing", answer.get("missing"))
                    break
    return answer, text, trace, secs


def _parse(text):
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        return json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        return {}


def show_trace(trace):
    for i, (name, arg, out) in enumerate(trace, 1):
        print(f"\n[{i}] {name}: {arg}\n    -> {out[:300]}{'...' if len(out) > 300 else ''}")


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("ask", "diagnose"):
        sys.exit(__doc__)
    if sys.argv[1] == "ask":
        text, trace, secs = ask(" ".join(sys.argv[2:]))
        print(f"\n=== ANSWER ({MODEL}, {secs:.0f}s, {len(trace)} tool calls) ===\n{text.strip()}")
    else:
        ans, text, trace, secs = diagnose(sys.argv[2], use_contract="--no-contract" not in sys.argv)
        print(f"\n=== DIAGNOSIS ({MODEL}, {secs:.0f}s, {len(trace)} tool calls) ===\n{json.dumps(ans, indent=2)}")
    if _drv:
        _drv.close()
