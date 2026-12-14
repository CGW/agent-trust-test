# clickhouse-agent-trust-test

**Findings page:** https://cgw-portfolio.vercel.app/clickhouse/

**Can you trust the agent's answer?** A small, independent test of an AI agent answering plain-English questions about UK house sales through ClickHouse's open-source MCP server. Every answer is graded against a SQL answer key, and the test measures what makes answers more trustworthy and cheaper.

One example: "What was the average property price in Walsall in 2018?" The correct mean is £497k, but one £415M sale drags it far above a typical home (median £155k). A good answer says so. Many agent answers don't.

The full write-up is in **[REPORT.md](REPORT.md)**.

## Results (3 fresh runs per setup, 54 questions, prompt caching on)

| Setup | Correct of 54 | 12 held-out traps | 3 plain controls | Cost per answer |
|---|---|---|---|---|
| **Haiku 5.5 + data checks** | **49, 49, 49** | **11, 11, 11** | 3, 3, 3 | **$0.0009** |
| Sonnet 5.5, no checks | 43, 45, 44 | 4, 5, 5 | 3, 3, 3 | $0.0125 |
| Haiku 5.5, no checks | 37, 42, 36 | 2, 4, 1 | 2, 3, 2 | $0.0009 |

Costs are at Anthropic's public list prices (checked 14 Dec 2026). The 15 held-out questions were written and hashed before any run on them; 6 were written before the data checks existed. On the 39 original questions Sonnet is still slightly ahead (36.3 against 35). Earlier rounds (cheat-sheet versions, a confidence-based router, Sonnet with checks, no caching) are in `results/` and described in the report.

## How it works

- **Data:** [HM Land Registry Price Paid data](https://www.gov.uk/government/statistical-data-sets/price-paid-data-downloads), 31.8M sales from 1995 to Oct 2026, in table `uk.uk_price_paid`. The early runs used ClickHouse's public playground (`sql-clickhouse.clickhouse.com`, user `demo`). The demo user's quota (60 queries per hour) was too low for repeated runs, so later runs used a ClickHouse Cloud trial loaded with the same snapshot. All 39 checked answers matched.
- **Agent:** Claude, via the Anthropic API, calling the `mcp-clickhouse` tools (`list_databases`, `list_tables`, `run_query`). The server is read-only by default.
- **Data checks (`data_checks.py`):** after each `run_query`, the agent's own WHERE clause is re-run to look for:
  - extreme sales that move the mean by 25% or more;
  - under-filled recent months;
  - a sharp property-mix difference between new builds and existing homes.

  When one fires, a short `[data check]` note is added to the tool result. The checks never see the question.
- **Grading (`grade.py`):** numbers and lists are compared in code with tolerances. Free-text answers go to a Claude Haiku judge with a rubric: 3 votes per answer, majority wins. `scripts/judge_calibration.py` checks that the judge fails 8 deliberately wrong answers; it fails all 8.
- **Tracing:** Langfuse (optional) records every answer, query and token count.

## Run it

```bash
python -m venv .venv && . .venv/bin/activate
pip install mcp-clickhouse anthropic langfuse pyyaml python-dotenv clickhouse-connect
cp .env.example .env            # add ANTHROPIC_API_KEY (Langfuse optional)
python scripts/build_key.py     # answer key from the expected SQL (playground by default)
python run_quiz.py --run demo --prompt baseline --limit 5
python grade.py demo
# with your own ClickHouse Cloud service and the data checks:
CH_TARGET=cloud PROMPT_CACHE=1 DATA_CHECKS=1 python run_quiz.py --run checks --prompt baseline_checks --extra questions_heldout.yaml --extra questions_heldout2.yaml
```

The public playground allows about 60 queries per hour for the demo user. A full 54-question run needs about 180.

## Files

`questions.yaml` and the two `questions_heldout*.yaml` files hold the questions, expected SQL and rubrics. `answer_key.json` holds the answers computed from the SQL, plus a log of every correction made to the test. `prompts/` holds the system prompts. `results/` holds per-run CSVs and summaries. `scripts/` holds the key builder, drift check and judge calibration.

## Test corrections (disclosed)

The agent exposed 5 errors in my test. Two came from "London" meaning both a town and a county. The others were ISO codes accepted as region names, a rubric that missed one year, and a reading of "last month" I hadn't allowed for. I also tightened the judge after one verdict flipped between gradings. Each change, with its SQL, is logged under `corrections` in `answer_key.json` and applied to every run.

## Related ClickHouse work

This is an independent test on public data. It makes no claim about ClickHouse's internal setup or costs. Several points sit close to things ClickHouse has published:

- **[ClickHouse Agents public beta](https://clickhouse.com/blog/clickhouse-agents-beta)** ships Claude Sonnet and Haiku as defaults and lists a "trust feedback loop" with Langfuse as future work. The data checks here are one possible input to that loop.
- **[data-agent-mnist](https://clickhouse.com/blog/agentic-analytics-benchmark-data-agent-mnist)** is a 201-question agent benchmark across 29 models. It reports that cheaper models give up a few points at a fraction of the cost, and that "wrong plan" errors dominate. It grades with a 3-model majority-vote jury. The judgment-call failures here (outliers, mix, partial periods) are specific examples of "wrong plan" errors.
- **[Semantic layer / AGENTS.md guidance](https://clickhouse.com/docs/use-cases/AI_ML/AIChat/semantic-layer)** warns against over-specific rules. The cheat-sheet result in REPORT.md is a measured case of that.

I found nothing published by ClickHouse on prompt caching, model self-confidence for routing, or answer-level data checks. That doesn't mean they haven't done the work.

---
Built with Claude Code. Public data only. Contains HM Land Registry data © Crown copyright and database right 2026, licensed under the Open Government Licence v3.0.
Concept prototype by Christopher Grant Ward. Not a ClickHouse product.
