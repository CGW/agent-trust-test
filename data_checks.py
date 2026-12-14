"""Automatic data checks, run after every successful run_query the agent makes.

They look only at the rows the agent's own WHERE clause selects, never at the question,
and append short "[data check]" notes to the tool result when something looks off:
  1. extreme values  - one sale far above the median pulls the mean
  2. recent months   - the latest months are under-filled (registration lag)
  3. property mix    - new builds vs existing homes differ sharply in share of flats
Generic thresholds, written after seeing three failure types in earlier runs and
evaluated on six held-out questions written before this file existed.
"""
import re

TABLE_RE = re.compile(r"\bfrom\s+uk\.uk_price_paid\b(?:\s+(?:as\s+)?(?!where\b|group\b|order\b|limit\b|final\b)(\w+))?", re.I)
STOP_RE = re.compile(r"(group\s+by|order\s+by|limit|having|settings|union|format|window|qualify)\b", re.I)


def extract_filter(sql):
    """Return (alias or None, where-condition string or '1') for the first uk.uk_price_paid scan, or None."""
    m = TABLE_RE.search(sql)
    if not m:
        return None
    alias = m.group(1)
    rest = sql[m.end():]
    w = re.match(r"\s*(?:final\s+)?(?:prewhere\s+.+?\s+)?where\s", rest, re.I | re.S)
    if not w:
        return alias, "1"
    body, depth, i = rest[w.end():], 0, 0
    while i < len(body):
        ch = body[i]
        if ch in "'\"":
            j = body.find(ch, i + 1)
            i = len(body) if j < 0 else j + 1
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            if depth == 0:
                break
            depth -= 1
        elif depth == 0 and (i == 0 or body[i - 1].isspace()) and STOP_RE.match(body, i):
            break
        i += 1
    cond = body[:i].strip().rstrip(";")
    return alias, cond or "1"


def _src(alias):
    return f"uk.uk_price_paid AS {alias}" if alias else "uk.uk_price_paid"


def _col(alias, c):
    return f"{alias}.{c}" if alias else c


def run_checks(client, sql, state):
    """state: dict per question, used to avoid repeating the same note. Returns note text ('' if none)."""
    f = extract_filter(sql)
    if not f:
        return ""
    alias, cond = f
    notes = []
    P, D, T, N = (_col(alias, c) for c in ("price", "date", "type", "is_new"))
    try:
        # 1. extreme values
        n, med, mean, mx = client.query(
            f"SELECT count(), medianExact({P}), avg({P}), max({P}) FROM {_src(alias)} WHERE {cond}").result_rows[0]
        if n >= 20 and med and mx >= 50 * med and "outlier" not in state:
            mean_ex = client.query(f"SELECT avgIf({P}, {P} < {50 * med}) FROM {_src(alias)} WHERE {cond}").result_rows[0][0]
            if mean_ex and mean >= 1.25 * mean_ex:   # extreme sales move the mean by 25%+
                state["outlier"] = True
                notes.append(f"[data check: extreme values] The {n:,} rows matching this filter include a sale of £{mx:,.0f}, "
                             f"{mx / med:,.0f}x the median (£{med:,.0f}). It pulls the mean to £{mean:,.0f}; without sales "
                             f"above 50x the median the mean is £{mean_ex:,.0f}. Answer what was asked, and mention this "
                             f"(for example with the median alongside).")
        # 2. incomplete recent months
        last_all = client.query("SELECT max(date) FROM uk.uk_price_paid").result_rows[0][0]
        last_f = client.query(f"SELECT max({D}) FROM {_src(alias)} WHERE {cond}").result_rows[0][0]
        if last_f and (last_all - last_f).days <= 92 and "recent" not in state:
            rows = client.query(
                f"SELECT toStartOfMonth({D}) AS m, count() FROM {_src(alias)} WHERE {cond} "
                f"AND {D} >= addMonths(toStartOfMonth(toDate('{last_all}')), -14) GROUP BY m ORDER BY m").result_rows
            if len(rows) >= 6:
                base = sorted(c for _, c in rows[:-3])
                typical = base[len(base) // 2] if base else 0
                thin = [(m, c) for m, c in rows[-3:] if typical and c < 0.7 * typical]
                if thin:
                    state["recent"] = True
                    shown = ", ".join(f"{m:%b %Y}: {c:,}" for m, c in thin)
                    notes.append(f"[data check: incomplete recent months] The data ends on {last_all}. Sales are registered "
                                 f"with a lag, so recent months are under-filled ({shown}; a typical month here has about "
                                 f"{typical:,}). Do not read a fall from these months; say they are incomplete.")
        # 3. property mix between new builds and existing homes
        if re.search(r"\bis_new\b", sql, re.I) and "mix" not in state:
            cond2 = re.sub(r"\b(?:\w+\.)?is_new\s*(?:=|!=|<>)\s*\d", "1", cond)
            mix = client.query(
                f"SELECT {N}, count(), countIf({T} = 'flat') / count() FROM {_src(alias)} WHERE {cond2} GROUP BY {N}").result_rows
            d = {int(k): (cnt, share) for k, cnt, share in mix}
            if 0 in d and 1 in d and d[0][0] >= 30 and d[1][0] >= 30 and abs(d[1][1] - d[0][1]) >= 0.25:
                state["mix"] = True
                notes.append(f"[data check: property mix] New builds and existing homes here have very different mixes: "
                             f"flats are {d[1][1]:.0%} of new builds but {d[0][1]:.0%} of existing homes. An overall "
                             f"price comparison mixes this with price; also compare within property type before concluding.")
    except Exception as e:  # a check must never break the agent's run
        return ""
    return "\n".join(notes)
