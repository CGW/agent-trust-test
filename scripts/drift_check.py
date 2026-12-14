"""Before each run: confirm the data (playground, or his Cloud service with CH_TARGET=cloud) still matches the answer key (row count, last sale date)."""
import json, pathlib, sys, clickhouse_connect
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from dotenv import load_dotenv
load_dotenv(ROOT / ".env", override=True)
from chconn import ch_conn
_c = ch_conn()
key = json.loads((ROOT / "answer_key.json").read_text())["answers"]
c = clickhouse_connect.get_client(host=_c["host"], port=int(_c["port"]), username=_c["user"], password=_c["password"], secure=True)
rows, last = c.query("SELECT count(), toString(max(date)) FROM uk.uk_price_paid").result_rows[0]
ok = rows == key["E01"]["value"] and last == "2026-10-30"
print(f"rows {rows} (key {key['E01']['value']}), last sale {last} (key 2026-10-30): {'OK' if ok else 'DRIFT - rebuild the key before running'}")
sys.exit(0 if ok else 1)
