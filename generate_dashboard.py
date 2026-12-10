import requests
import os
import json
import math
from datetime import datetime, timezone

# --- Turso settings (same pattern as sync_thingspeak_to_turso.py) ---
TURSO_URL = os.environ["TURSO_DATABASE_URL"].replace("libsql://", "https://")
TURSO_AUTH_TOKEN = os.environ["TURSO_AUTH_TOKEN"]
PIPELINE_URL = f"{TURSO_URL}/v2/pipeline"

HEADERS = {
    "Authorization": f"Bearer {TURSO_AUTH_TOKEN}",
    "Content-Type": "application/json",
}

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_FILE = os.path.join(SCRIPT_DIR, "dashboard_template.html")

OUTPUT_DIR = os.path.join(SCRIPT_DIR, "docs")
OUTPUT_FILE = os.path.join(OUTPUT_DIR, "index.html")


def hrana_value(v):
    if v is None:
        return {"type": "null"}
    if isinstance(v, bool):
        return {"type": "integer", "value": str(int(v))}
    if isinstance(v, int):
        return {"type": "integer", "value": str(v)}
    if isinstance(v, float):
        return {"type": "float", "value": v}
    return {"type": "text", "value": str(v)}


def execute_sql(sql, args=None):
    body = {
        "requests": [
            {"type": "execute", "stmt": {"sql": sql, "args": [hrana_value(a) for a in (args or [])]}},
            {"type": "close"},
        ]
    }
    resp = requests.post(PIPELINE_URL, headers=HEADERS, json=body, timeout=20)
    resp.raise_for_status()
    data = resp.json()
    for result in data.get("results", []):
        if result.get("type") == "error":
            raise RuntimeError(f"Turso SQL error: {result.get('error')}")
    return data


def parse_rows(result_data):
    rows_out = []
    for result in result_data.get("results", []):
        if result.get("type") != "ok":
            continue
        resp = result.get("response", {}).get("result")
        if not resp:
            continue
        cols = [c["name"] for c in resp.get("cols", [])]
        for row in resp.get("rows", []):
            values = []
            for cell in row:
                if cell.get("type") == "null":
                    values.append(None)
                elif cell.get("type") == "integer":
                    values.append(int(cell["value"]))
                elif cell.get("type") == "float":
                    values.append(float(cell["value"]))
                else:
                    values.append(cell.get("value"))
            rows_out.append(dict(zip(cols, values)))
    return rows_out


def fetch_recent(table, limit=200):
    data = execute_sql(f"SELECT * FROM {table} ORDER BY entry_id DESC LIMIT ?", [limit])
    rows = parse_rows(data)
    rows.reverse()
    return rows


def safe_round(value, decimals=1):
    if value is None:
        return None
    try:
        f = float(value)
        if math.isnan(f) or math.isinf(f):
            return None
        return round(f, decimals)
    except (TypeError, ValueError):
        return None


def summarize(values):
    clean = [v for v in values if v is not None]
    if not clean:
        return {"latest": None, "min": None, "max": None, "avg": None}
    return {
        "latest": safe_round(clean[-1]),
        "min": safe_round(min(clean)),
        "max": safe_round(max(clean)),
        "avg": safe_round(sum(clean) / len(clean)),
    }


def load_template():
    with open(TEMPLATE_FILE, "r", encoding="utf-8") as f:
        return f.read()


def build_dashboard(ch1_rows, ch2_rows):
    labels1 = [r.get("created_at", "") for r in ch1_rows]
    labels2 = [r.get("created_at", "") for r in ch2_rows]

    ch1 = {
        "labels": labels1,
        "aht_temp": [r.get("aht_temp") for r in ch1_rows],
        "bmp_temp": [r.get("bmp_temp") for r in ch1_rows],
        "dht_temp": [r.get("dht_temp") for r in ch1_rows],
        "aht_hum": [r.get("aht_hum") for r in ch1_rows],
        "dht_hum": [r.get("dht_hum") for r in ch1_rows],
        "bmp_pres": [r.get("bmp_pres") for r in ch1_rows],
        "bmp_alt": [r.get("bmp_alt") for r in ch1_rows],
    }
    ch2 = {
        "labels": labels2,
        "aht2_temp": [r.get("aht2_temp") for r in ch2_rows],
        "bmp2_temp": [r.get("bmp2_temp") for r in ch2_rows],
        "aht2_hum": [r.get("aht2_hum") for r in ch2_rows],
        "bmp2_pres": [r.get("bmp2_pres") for r in ch2_rows],
        "bmp2_alt": [r.get("bmp2_alt") for r in ch2_rows],
    }

    summary = {
        "ch1_aht_temp": summarize(ch1["aht_temp"]),
        "ch1_aht_hum": summarize(ch1["aht_hum"]),
        "ch1_bmp_pres": summarize(ch1["bmp_pres"]),
        "ch1_dht_temp": summarize(ch1["dht_temp"]),
        "ch2_aht2_temp": summarize(ch2["aht2_temp"]),
        "ch2_aht2_hum": summarize(ch2["aht2_hum"]),
        "ch2_bmp2_pres": summarize(ch2["bmp2_pres"]),
    }

    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    template = load_template()
    html = template.replace("__CH1_DATA__", json.dumps(ch1)) \
                    .replace("__CH2_DATA__", json.dumps(ch2)) \
                    .replace("__SUMMARY_DATA__", json.dumps(summary)) \
                    .replace("__GENERATED_AT__", generated_at)
    return html


def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    ch1_rows = fetch_recent("channel1_readings", limit=200)
    ch2_rows = fetch_recent("channel2_readings", limit=200)
    html = build_dashboard(ch1_rows, ch2_rows)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"Dashboard written to {OUTPUT_FILE} ({len(ch1_rows)} ch1 rows, {len(ch2_rows)} ch2 rows)")


if __name__ == "__main__":
    main()
