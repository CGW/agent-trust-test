"""Run the 30-question quiz: Claude answers each question through ClickHouse's
official MCP server (mcp-clickhouse, read-only) against the public playground.

Usage:  python run_quiz.py --run A --prompt baseline   [--only E01,T04] [--limit 3]
Writes: logs/<run>.jsonl (full transcript per question). Grade with grade.py.
Keys come from .env (never committed). Langfuse tracing is on when its keys are set.
"""
import argparse, asyncio, json, os, pathlib, re, sys, time
import yaml
from dotenv import load_dotenv
from anthropic import AsyncAnthropic
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = pathlib.Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

AGENT_MODEL = os.environ.get("AGENT_MODEL", "claude-sonnet-5-5")
MAX_TOOL_CALLS = int(os.environ.get("MAX_TOOL_CALLS", "12"))
PROMPT_CACHE = os.environ.get("PROMPT_CACHE") == "1"
DATA_CHECKS = os.environ.get("DATA_CHECKS") == "1"     # automatic [data check] notes on run_query results (data_checks.py)   # Anthropic prompt caching on tools, system and conversation
MAX_ROWS_TO_MODEL = 200          # rows of a query result shown to the model
from chconn import ch_conn
_c = ch_conn()
CH_ENV = {   # mcp-clickhouse stays read-only by default (no CLICKHOUSE_ALLOW_WRITE_ACCESS)
    "CLICKHOUSE_HOST": _c["host"], "CLICKHOUSE_PORT": _c["port"],
    "CLICKHOUSE_USER": _c["user"], "CLICKHOUSE_PASSWORD": _c["password"],
    "CLICKHOUSE_SECURE": "true", "CLICKHOUSE_VERIFY": "true",
}

# Identical tool calls within one run reuse the first result. The public playground's demo user
# allows 20 queries per normalized query shape per hour; list_tables and repeated sanity queries
# would otherwise exhaust it. The data does not change during a run, so answers are unaffected.
CACHE = {}
CHECK_CLIENT = None
import data_checks

def langfuse_client():
    if not (os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY")):
        return None
    from langfuse import Langfuse
    lf = Langfuse()
    return lf if lf.auth_check() else None

def system_prompt(name):
    return (ROOT / "prompts" / f"{name}.md").read_text() + "\n\n" + (ROOT / "prompts" / "_answer_format.md").read_text()

def trim_result(text):
    try:
        data = json.loads(text)
        if isinstance(data, dict) and isinstance(data.get("rows"), list) and len(data["rows"]) > MAX_ROWS_TO_MODEL:
            n = len(data["rows"]); data["rows"] = data["rows"][:MAX_ROWS_TO_MODEL]
            data["note"] = f"truncated to {MAX_ROWS_TO_MODEL} of {n} rows"
            return json.dumps(data)
    except Exception:
        pass
    return text[:20000]

def parse_final(text):
    m = re.findall(r"<final>(.*?)</final>", text, flags=re.S)
    if not m:
        return None
    try:
        return json.loads(m[-1].strip())
    except Exception:
        return {"_unparsed": m[-1].strip()}

async def ask(client, session, tools, sysmsg, q, lf, run):
    messages = [{"role": "user", "content": q["question"]}]
    check_state = {}
    rec = {"id": q["id"], "tier": q["tier"], "question": q["question"], "run": run, "model": AGENT_MODEL, "prompt_cache": PROMPT_CACHE,
           "data_checks": DATA_CHECKS, "check_notes": [],
           "tool_calls": [], "input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0,
           "cache_write_tokens": 0, "api_calls": 0, "error": None}
    t0 = time.time()
    span_cm = span = None
    if lf:
        try:
            span_cm = lf.start_as_current_observation(name=f"{run}:{q['id']}", as_type="agent",
                                                      input=q["question"], metadata={"run": run, "tier": q["tier"]})
            span = span_cm.__enter__()
        except Exception:
            span_cm = span = None
    final_text = ""
    prior = ""
    try:
        while True:
            if PROMPT_CACHE:
                # cache breakpoints: tools + system (stable) and the newest message (conversation so far)
                for m in messages:
                    if isinstance(m["content"], list):
                        for blk in m["content"]:
                            blk.pop("cache_control", None)
                last = messages[-1]
                if isinstance(last["content"], str):
                    last["content"] = [{"type": "text", "text": last["content"]}]
                last["content"][-1]["cache_control"] = {"type": "ephemeral"}
                sys_arg = [{"type": "text", "text": sysmsg, "cache_control": {"type": "ephemeral"}}]
                tools_arg = tools[:-1] + [{**tools[-1], "cache_control": {"type": "ephemeral"}}]
            else:
                sys_arg, tools_arg = sysmsg, tools
            resp = await client.messages.create(model=AGENT_MODEL, max_tokens=8000, system=sys_arg,
                                                tools=tools_arg, messages=messages)
            rec["api_calls"] += 1
            u = resp.usage
            rec["input_tokens"] += u.input_tokens; rec["output_tokens"] += u.output_tokens
            rec["cache_read_tokens"] += getattr(u, "cache_read_input_tokens", 0) or 0
            rec["cache_write_tokens"] += getattr(u, "cache_creation_input_tokens", 0) or 0
            if lf:
                try:
                    with lf.start_as_current_observation(name="claude", as_type="generation", model=AGENT_MODEL,
                                                         usage_details={"input": u.input_tokens, "output": u.output_tokens}):
                        pass
                except Exception:
                    pass
            messages.append({"role": "assistant", "content": [b.model_dump(exclude_none=True) for b in resp.content]})
            uses = [b for b in resp.content if b.type == "tool_use"]
            if resp.stop_reason != "tool_use" or not uses:
                final_text = "".join(b.text for b in resp.content if b.type == "text")
                if "<final>" not in final_text and not rec.get("format_nudge"):
                    rec["format_nudge"] = True   # counted in results; format help only, no new information
                    messages.append({"role": "user", "content": "Please end with the <final>{...}</final> block described in your instructions."})
                    prior = final_text
                    continue
                if rec.get("format_nudge"):
                    final_text = prior + "\n" + final_text
                break
            if len(rec["tool_calls"]) >= MAX_TOOL_CALLS:
                rec["error"] = f"stopped after {MAX_TOOL_CALLS} tool calls"
                final_text = "".join(b.text for b in resp.content if b.type == "text")
                break
            results = []
            for b in uses:
                tc0 = time.time()
                ck = (b.name, json.dumps(b.input, sort_keys=True))
                cached = ck in CACHE
                try:
                    if cached:
                        out, is_err = CACHE[ck]
                    else:
                        r = await session.call_tool(b.name, b.input)
                        out = "\n".join(c.text for c in r.content if getattr(c, "type", "") == "text")
                        is_err = bool(getattr(r, "is_error", False) or getattr(r, "isError", False))
                        if not is_err:
                            CACHE[ck] = (out, is_err)
                except Exception as e:
                    out, is_err = f"tool error: {e}", True
                if "QUOTA_EXCEEDED" in out:
                    rec["quota_hit"] = True
                if DATA_CHECKS and b.name == "run_query" and not is_err and CHECK_CLIENT is not None:
                    note = await asyncio.to_thread(data_checks.run_checks, CHECK_CLIENT, b.input.get("query", ""), check_state)
                    if note:
                        rec["check_notes"].append(note)
                        out = out + "\n\n" + note
                rec["tool_calls"].append({"tool": b.name, "input": b.input, "ms": int(1000 * (time.time() - tc0)), "cached": cached,
                                          "error": is_err, "output_head": out[:600]})
                if lf:
                    try:
                        with lf.start_as_current_observation(name=b.name, as_type="tool", input=b.input, output=out[:2000]):
                            pass
                    except Exception:
                        pass
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": trim_result(out), "is_error": is_err})
            messages.append({"role": "user", "content": results})
    except Exception as e:
        rec["error"] = f"{type(e).__name__}: {e}"
    rec["latency_s"] = round(time.time() - t0, 2)
    rec["final_text"] = final_text
    rec["final"] = parse_final(final_text)
    rec["sql"] = [tc["input"].get("query") for tc in rec["tool_calls"] if tc["tool"] == "run_query"]
    if span:
        try:
            span.update(output=final_text[-2000:])
            rec["trace_id"] = lf.get_current_trace_id()
            span_cm.__exit__(None, None, None)
        except Exception:
            pass
    return rec

async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True); ap.add_argument("--prompt", required=True)
    ap.add_argument("--only"); ap.add_argument("--limit", type=int)
    ap.add_argument("--extra", action="append", default=[], help="extra question files, e.g. questions_heldout.yaml")
    ap.add_argument("--resume", action="store_true", help="skip questions already in logs/<run>.jsonl without error or quota flag")
    a = ap.parse_args()
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("ANTHROPIC_API_KEY missing: add it to .env")
    qs = yaml.safe_load((ROOT / "questions.yaml").read_text())
    for extra in a.extra:
        qs += yaml.safe_load((ROOT / extra).read_text())
    if a.only: qs = [q for q in qs if q["id"] in a.only.split(",")]
    if a.limit: qs = qs[: a.limit]
    sysmsg = system_prompt(a.prompt)
    lf = langfuse_client()
    global CHECK_CLIENT
    if DATA_CHECKS:
        import clickhouse_connect
        CHECK_CLIENT = clickhouse_connect.get_client(host=_c["host"], port=int(_c["port"]), username=_c["user"],
                                                     password=_c["password"], secure=True, settings={"readonly": 1})
    print(f"target {os.environ.get('CH_TARGET', 'playground')} · checks {'on' if DATA_CHECKS else 'off'} · run {a.run} · prompt {a.prompt} · model {AGENT_MODEL} · {len(qs)} questions · langfuse {'on' if lf else 'off'}")
    client = AsyncAnthropic(max_retries=6, base_url=os.environ.get("PUBLIC_ANTHROPIC_BASE", "https://api.anthropic.com"))
    params = StdioServerParameters(command=sys.executable, args=["-m", "mcp_clickhouse.main"], env={**os.environ, **CH_ENV})
    out = ROOT / "logs" / f"{a.run}.jsonl"
    done = {}
    if a.resume and out.exists():
        for line in out.read_text().splitlines():
            r0 = json.loads(line)
            if not r0.get("quota_hit") and not (r0.get("error") and not r0.get("final_text")):
                done[r0["id"]] = line
        qs = [q for q in qs if q["id"] not in done]
        print(f"resume: {len(done)} kept, {len(qs)} to run")
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as session:
            await session.initialize()
            tools = [{"name": t.name, "description": t.description or "", "input_schema": t.input_schema}
                     for t in (await session.list_tools()).tools]
            with out.open("w") as f:
                for line in done.values():
                    f.write(line + "\n")
                for q in qs:
                    rec = await ask(client, session, tools, sysmsg, q, lf, a.run)
                    rec["prompt"] = a.prompt
                    f.write(json.dumps(rec) + "\n"); f.flush()
                    ans = (rec["final"] or {}).get("answer") if isinstance(rec["final"], dict) else None
                    print(f"{q['id']} {rec['latency_s']:>6}s calls={len(rec['tool_calls'])} answer={json.dumps(ans)[:70]} {rec['error'] or ''}{' QUOTA' if rec.get('quota_hit') else ''}")
    if lf: lf.flush()
    print("wrote", out)

if __name__ == "__main__":
    asyncio.run(main())
