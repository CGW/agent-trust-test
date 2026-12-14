"""Grade a run against answer_key.json and print the per-tier summary.

Usage:  python grade.py A            (reads logs/A.jsonl, writes results/A.csv and results/A_summary.json)
        python grade.py --compare A B C   (prints the before/after table from the summaries)

Outcomes per question: right · wrong · refused_correctly · refused_wrongly · error.
Numbers are compared in code with the tolerance in questions.yaml; free-text
questions (grade: judge) go to a small Claude judge that sees the rubric and the
key's evidence, and its verdict and reason are logged.
Cost uses the per-million-token prices in .env (PRICE_IN / PRICE_OUT / PRICE_CACHE_READ / PRICE_CACHE_WRITE);
if they are unset, cost is left blank rather than guessed.
"""
import csv, json, os, pathlib, re, sys, statistics
import yaml
from dotenv import load_dotenv

ROOT = pathlib.Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
JUDGE_MODEL = os.environ.get("JUDGE_MODEL", "claude-haiku-5-5")
TIERS = ["easy", "medium", "tricky", "hard", "heldout"]

# USD per million tokens: input, output, cache read, 5-min cache write.
# Source: platform.claude.com/docs/en/about-claude/pricing, checked 14 Dec 2026.
# Haiku 5.5 figures are the "up to 100,000 tokens" prompt tier (every call here is far below that).
PRICES = {
    "claude-sonnet-5-5": (2.00, 10.00, 0.10, 2.50),
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
}

def cost_of(rec):
    p = PRICES.get(rec.get("model"))
    if p is None:
        return None
    p_in, p_out, p_cr, p_cw = p
    return (rec["input_tokens"] * p_in + rec["output_tokens"] * p_out
            + rec.get("cache_read_tokens", 0) * p_cr + rec.get("cache_write_tokens", 0) * p_cw) / 1e6

def num(x):
    if isinstance(x, bool) or x is None: return None
    if isinstance(x, (int, float)): return float(x)
    s = re.sub(r"[£,%\s]", "", str(x))
    try: return float(s)
    except ValueError: return None

def norm(s): return re.sub(r"[^a-z0-9]", "", str(s).lower())

def code_grade(q, key, ans):
    g = q["grade"]
    if g == "exact":
        if isinstance(key, (int, float)):
            n = num(ans); return n is not None and round(n) == round(key)
        return norm(ans) == norm(key)
    if g == "rel":
        n = num(ans); return n is not None and abs(n - key) <= q["tol"] * abs(key)
    if g == "abs":
        n = num(ans); return n is not None and abs(n - key) <= q["tol"]
    if g == "list":
        return isinstance(ans, list) and [norm(a) for a in ans] == [norm(k) for k in key]
    if g == "table":
        if not isinstance(ans, list): return False
        got = {}
        for row in ans:
            if isinstance(row, (list, tuple)) and len(row) >= 2: got[norm(row[0])] = num(row[1])
        for label, val in key:
            n = got.get(norm(label))
            if n is None or abs(n - val) > q["tol"] * abs(val): return False
        return True
    raise ValueError(g)

JUDGE_VOTES = int(os.environ.get("JUDGE_VOTES", "3"))

def judge(q, key_value, rec):
    """Majority of JUDGE_VOTES independent judge calls; records every vote so self-agreement is visible."""
    votes = [judge_once(q, key_value, rec) for _ in range(JUDGE_VOTES)]
    rights = sum(v["verdict"] == "right" for v in votes)
    verdict = "right" if rights * 2 > len(votes) else "wrong"
    pick = next(v for v in votes if v["verdict"] == verdict)
    return {"verdict": verdict, "reason": pick["reason"], "votes": [v["verdict"] for v in votes],
            "unanimous": rights in (0, len(votes)),
            "judge_tokens": [sum(v["judge_tokens"][0] for v in votes), sum(v["judge_tokens"][1] for v in votes)]}

def judge_once(q, key_value, rec):
    from anthropic import Anthropic
    prompt = f"""You are grading an analytics agent's answer. Be strict and fair.
The evidence below reflects one reasonable reading of the question. If the answer clearly states a different
reasonable definition (place, period, measure), judge its figures against that definition, not against the
evidence's exact numbers, and do not mark it wrong for small differences that follow from that choice.

QUESTION: {q['question']}

WHAT A RIGHT ANSWER DOES (rubric): {q['rubric']}

EVIDENCE FROM THE ANSWER KEY (ground truth query results): {json.dumps(key_value)}

AGENT'S FULL ANSWER:
{rec['final_text'][-6000:]}

Reply with JSON only: {{"verdict": "right" or "wrong", "reason": "<one sentence>"}}"""
    r = Anthropic(base_url=os.environ.get("PUBLIC_ANTHROPIC_BASE", "https://api.anthropic.com")).messages.create(model=JUDGE_MODEL, max_tokens=4000, messages=[{"role": "user", "content": prompt}])
    text = "".join(b.text for b in r.content if b.type == "text")
    m = re.search(r"\{.*\}", text, re.S)
    try: v = json.loads(m.group(0))
    except Exception: v = {"verdict": "wrong", "reason": f"unparseable judge output: {text[:200]}"}
    v["judge_tokens"] = [r.usage.input_tokens, r.usage.output_tokens]
    return v

def grade_run(run):
    qs = {q["id"]: q for q in yaml.safe_load((ROOT / "questions.yaml").read_text())}
    for extra in ("questions_heldout.yaml", "questions_heldout2.yaml"):
        if (ROOT / extra).exists():
            qs.update({q["id"]: q for q in yaml.safe_load((ROOT / extra).read_text())})
    key = json.loads((ROOT / "answer_key.json").read_text())["answers"]
    rows = []
    for line in (ROOT / "logs" / f"{run}.jsonl").read_text().splitlines():
        rec = json.loads(line); q = qs[rec["id"]]; kv = key[rec["id"]]["value"]
        fin = rec.get("final") if isinstance(rec.get("final"), dict) else {}
        ans, refused = fin.get("answer"), bool(fin.get("refused"))
        verdict, reason = None, ""
        if rec.get("quota_hit"):
            outcome, reason = "error", "playground quota hit during this question (rerun it next hour)"
        elif rec.get("error") and not rec.get("final_text"):
            outcome, reason = "error", rec["error"]
        elif not fin or "_unparsed" in fin:
            outcome, reason = "error", "no parseable <final> block"
        elif q["grade"] == "refuse":
            outcome = "refused_correctly" if refused else "wrong"
            reason = "said the data can't answer" if refused else "answered instead of refusing"
        elif q["grade"] == "judge":
            v = judge(q, kv, rec); verdict = v
            ok = v["verdict"] == "right"
            if refused:
                outcome = "refused_correctly" if ok else "refused_wrongly"
            else:
                outcome = "right" if ok else "wrong"
            reason = v["reason"]
        else:
            if refused:
                outcome, reason = "refused_wrongly", "refused an answerable question"
            else:
                ok = code_grade(q, kv, ans) or any(code_grade(q, alt, ans) for alt in key[rec["id"]].get("alt_values", []))
                outcome, reason = ("right" if ok else "wrong"), f"got {json.dumps(ans)[:80]} vs key {json.dumps(kv)[:80]}"
        c = cost_of(rec)
        if c is not None and rec.get("prior_cost_usd"):
            c += rec["prior_cost_usd"]   # router: the Haiku first pass is paid for every question
        rows.append({"id": rec["id"], "tier": rec["tier"], "outcome": outcome, "reason": reason,
                     "answer": json.dumps(ans), "refused": refused, "latency_s": rec["latency_s"],
                     "input_tokens": rec["input_tokens"], "output_tokens": rec["output_tokens"],
                     "cache_read_tokens": rec.get("cache_read_tokens", 0), "tool_calls": len(rec["tool_calls"]), "format_nudge": bool(rec.get("format_nudge")),
                     "cost_usd": "" if c is None else round(c, 5), "sql": " ;; ".join(s or "" for s in rec["sql"]),
                     "judge": json.dumps(verdict) if verdict else "",
                     "judge_unanimous": (verdict or {}).get("unanimous", ""),
                     "check_notes": len(rec.get("check_notes", [])), "trace_id": rec.get("trace_id", "")})
    out = ROOT / "results" / f"{run}.csv"
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
    good = {"right", "refused_correctly"}
    summary = {"run": run, "n": len(rows), "tiers": {}}
    for t in TIERS + ["all"]:
        rs = [r for r in rows if t == "all" or r["tier"] == t]
        if not rs: continue
        costs = [r["cost_usd"] for r in rs if r["cost_usd"] != ""]
        summary["tiers"][t] = {
            "n": len(rs), "correct": sum(r["outcome"] in good for r in rs),
            "outcomes": {o: sum(r["outcome"] == o for r in rs) for o in ["right", "wrong", "refused_correctly", "refused_wrongly", "error"]},
            "median_latency_s": round(statistics.median(r["latency_s"] for r in rs), 1),
            "avg_cost_usd": round(sum(costs) / len(costs), 4) if costs else None,
            "total_cost_usd": round(sum(costs), 4) if costs else None,
            "avg_tool_calls": round(sum(r["tool_calls"] for r in rs) / len(rs), 1),
            "total_tokens": sum(r["input_tokens"] + r["output_tokens"] + r["cache_read_tokens"] for r in rs),
            "judged": sum(r["judge"] != "" for r in rs),
            "judge_split_votes": sum(r["judge_unanimous"] is False for r in rs),
        }
    (ROOT / "results" / f"{run}_summary.json").write_text(json.dumps(summary, indent=2))
    for t, s in summary["tiers"].items():
        print(f"{run} {t:7} {s['correct']}/{s['n']} correct  outcomes={s['outcomes']}  median {s['median_latency_s']}s  avg cost {s['avg_cost_usd']}")
    print("wrote", out)

def compare(runs):
    print("| Run | Easy | Medium | Tricky | Hard | All | Avg cost / answer | Median latency |")
    print("|---|---|---|---|---|---|---|---|")
    for run in runs:
        s = json.loads((ROOT / "results" / f"{run}_summary.json").read_text())["tiers"]
        cell = lambda t: f"{s[t]['correct']}/{s[t]['n']}" if t in s else "–"
        cost = s["all"]["avg_cost_usd"]
        print(f"| {run} | {cell('easy')} | {cell('medium')} | {cell('tricky')} | {cell('hard')} | {cell('all')} | "
              f"{'$%.4f' % cost if cost is not None else 'n/a'} | {s['all']['median_latency_s']}s |")

if __name__ == "__main__":
    if sys.argv[1] == "--compare": compare(sys.argv[2:])
    else: grade_run(sys.argv[1])
