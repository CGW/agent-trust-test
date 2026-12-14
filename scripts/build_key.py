"""Run every expected_sql in questions.yaml once against the public playground
and save the results as answer_key.json. Answers are never typed by hand."""
import json, os, datetime, pathlib, yaml
import clickhouse_connect, sys as _s
_s.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parent.parent))
from dotenv import load_dotenv
load_dotenv(__import__('pathlib').Path(__file__).resolve().parent.parent / '.env', override=True)
from chconn import ch_conn
_c = ch_conn()

ROOT = pathlib.Path(__file__).resolve().parent.parent
client = clickhouse_connect.get_client(host=_c["host"], port=int(_c["port"]), username=_c["user"], password=_c["password"], secure=True)

def norm(v):
    if isinstance(v, (datetime.date, datetime.datetime)):
        return v.isoformat()
    if hasattr(v, "item"):
        return v.item()
    if isinstance(v, float):
        return round(v, 4)
    return v

def main():
    import sys
    only = sys.argv[1].split(",") if len(sys.argv) > 1 else None
    qs = yaml.safe_load((ROOT / "questions.yaml").read_text())
    if only:   # add/refresh only these ids, keep the rest of the existing key untouched
        qs = [q for q in qs if q["id"] in only]
        key = json.loads((ROOT / "answer_key.json").read_text())
        key.setdefault("additions", []).append({"at": datetime.datetime.utcnow().isoformat() + "Z", "ids": only})
    else:
        key = {"built_at": datetime.datetime.utcnow().isoformat() + "Z",
               "source": "uk.uk_price_paid on sql-clickhouse.clickhouse.com (demo user)",
               "answers": {}}
    for q in qs:
        sql = q.get("expected_sql")
        if not sql:
            key["answers"][q["id"]] = {"grade": q["grade"], "value": None}
            continue
        res = client.query(sql)
        rows = [[norm(c) for c in r] for r in res.result_rows]
        if q["grade"] in ("exact", "rel", "abs"):
            value = rows[0][0]
        elif q["grade"] == "list":
            value = [r[0] for r in rows]
        elif q["grade"] == "table":
            value = [[r[0], r[1]] for r in rows]
        else:  # judge / refuse: keep the evidence table for the judge
            value = {"columns": list(res.column_names), "rows": rows}
        key["answers"][q["id"]] = {"grade": q["grade"], "value": value}
        print(q["id"], json.dumps(value)[:160])
    (ROOT / os.environ.get("KEY_FILE", "answer_key.json")).write_text(json.dumps(key, indent=2))

if __name__ == "__main__":
    main()
