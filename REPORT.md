# Can you trust the agent's answer? A small test on public data

**What I tested.** A Claude agent answers plain-English questions about 31.8 million UK house sales (HM Land Registry Price Paid data) through ClickHouse's open-source MCP server, `mcp-clickhouse`. Every answer is graded against an answer key computed by SQL. For example, ask "What was the average property price in Walsall in 2018?" A correct number (£497k) can still mislead, because one £415M sale drags the average far above a typical home (median £155k). So the test checks judgment as well as arithmetic.

**Setup.** 54 questions: 10 easy, 10 medium, 10 tricky and 9 hard, plus 15 held-out questions written and locked (hashes in `questions_heldout*.sha256`) before any run on them. Six of the held-out questions were written before the fix below existed. The held-out set has 12 trap questions and 3 plain controls. Models: Claude Sonnet 5.5 and Claude Haiku 5.5. Free-text answers were graded by a Claude Haiku judge: 3 votes per answer, majority wins. The judge caught 8 out of 8 deliberately wrong answers in a calibration check. Costs are per answer at Anthropic's public list prices, not anyone's real bill. Database: a ClickHouse Cloud trial with the same snapshot as ClickHouse's public playground (all 39 checked answers matched).

## Results (3 fresh runs per setup, all 54 questions, all with prompt caching)

| Setup | Correct of 54 | 12 held-out traps | 3 plain controls | 39 original questions | Cost per answer |
|---|---|---|---|---|---|
| **Haiku 5.5 + data checks** | **49, 49, 49** | **11, 11, 11** | 3, 3, 3 | 35, 35, 35 | **$0.0009** |
| Sonnet 5.5, no checks | 43, 45, 44 | 4, 5, 5 | 3, 3, 3 | 36, 37, 36 | $0.0125 |
| Haiku 5.5, no checks | 37, 42, 36 | 2, 4, 1 | 2, 3, 2 | 33, 35, 33 | $0.0009 |

The success bar was set before these runs: Haiku with checks must average at least Sonnet's score, by more than the run-to-run spread. It did, 49 against 44, at about 1/14 of the cost. The lead comes from the trap questions. On the 39 original questions, Sonnet is still slightly ahead (36.3 against 35 on average). Earlier rounds (2 runs per setup) pointed the same way: Sonnet with checks scored 44 and 42 of 45. Prompt caching cut Sonnet's cost per answer about 4×, from $0.053 to $0.013.

**The data checks** run automatically after every query the agent makes. They look only at the rows the agent itself selected and add a one-line note when:
- a few extreme sales move the average by 25% or more;
- the latest months are under-filled because of registration lag;
- new builds and existing homes have very different property mixes.

They cost nothing extra in practice. Sonnet catches outliers by itself, but it got 7 of the 8 held-out mix and partial-month questions wrong in all three runs; with the checks, Haiku got all 8 but one ("Manchester, last three months") right in every run.

## Three real failures

1. **An outlier treated as typical.** Haiku answered "average price in Ashford, 2021" with £657k and no caveat. The median was £325k; one sale was recorded at £900M. With the checks on, the same model reports the mean and flags the outlier.
2. **A mix effect.** Haiku, asked whether new builds in Watford in 2022 were cheaper, compared all new builds with all existing homes and said yes (median £367.5k against £405k). With the checks on, it compared like with like and found new flats cost *more* than existing flats (£372.5k against £270k). Nearly all new builds there are flats, so the overall comparison was misleading.
3. **Context that hurt.** A hand-written data dictionary fixed the outlier trap but made Haiku narrow simple questions. It counted only one Manchester district (6,456 sales against 14,477) and dropped valid sales categories. The score fell from 36 to 32 of 39. A revised version with "answer at the level asked; add no filters the question didn't ask for" recovered it. Only the eval revealed the problem.

## What the fixes changed, and what they didn't

- **The checks worked where the model's own judgment didn't.** Asked to flag answers it was unsure of, Haiku flagged 19 answers across 4 runs, but only 1 of its 11 actual mistakes. Escalating on self-reported confidence didn't help.
- **Prompt caching cut Sonnet's cost about 4×,** with scores inside run-to-run noise. The checks then let a model costing about 1/14 as much outscore it on this test.
- **Not fixed:** "How many homes were sold in Manchester in the last three months?" beat every setup. On the 39 original questions, Haiku with checks still averages about 1 fewer correct than Sonnet.
- **The test itself had bugs:** 5 errors in my questions and keys, two of them because "London" means both a town and a county. Each correction is logged in `answer_key.json` with its SQL. It's a reminder that evals need evals.

## What I'd build next for the product

1. **Checks as a product surface:** outlier, freshness and mix notes shown to the user next to the answer, not just to the model. That makes trust visible.
2. **Eval sets from real questions,** in Langfuse, with the failure types above as tags. Every new context rule ships only if the eval doesn't regress.
3. **A cost-and-accuracy view per workspace:** cached Sonnet versus Haiku plus checks, decided by measurement, not by default.

This is a small, independent test: 54 questions, 3 fresh runs per setup, one dataset, 15 held-out questions. It says nothing about ClickHouse's internal setup or costs. Several findings sit close to things ClickHouse has published (see README, "Related ClickHouse work").

---
Built with Claude Code. Public data only. Contains HM Land Registry data © Crown copyright and database right 2026, licensed under the Open Government Licence v3.0.
Concept prototype by Christopher Grant Ward. Not a ClickHouse product.
