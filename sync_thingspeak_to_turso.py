import requests
import os
import math

# --- ThingSpeak settings ---
TS_CHANNEL_1_ID = "3608175"
TS_READ_KEY_1 = os.environ["TS_READ_KEY_1"]

TS_CHANNEL_2_ID = "3609763"
TS_READ_KEY_2 = os.environ["TS_READ_KEY_2"]

# --- Turso settings ---
TURSO_URL = os.environ["TURSO_DATABASE_URL"].replace("libsql://", "https://")
TURSO_AUTH_TOKEN = os.environ["TURSO_AUTH_TOKEN"]
PIPELINE_URL = f"{TURSO_URL}/v2/pipeline"

HEADERS = {
    "Authorization": f"Bearer {TURSO_AUTH_TOKEN}",
    "Content-Type": "application/json",
}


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
    resp = requests.post(PIPELINE_URL, headers=HEADERS, json=body, timeout=15)
    if resp.status_code != 200:
        print(f"STATUS: {resp.status_code}")
        print(f"BODY: {resp.text}")
    resp.raise_for_status()
    data = resp.json()
    for result in data.get("results", []):
        if result.get("type") == "error":
            raise RuntimeError(f"Turso SQL error: {result.get('error')}")
    return data

def fetch_thingspeak_feeds(channel_id, read_key, results=100):
    url = f"https://api.thingspeak.com/channels/{channel_id}/feeds.json"
    params = {"api_key": read_key, "results": results}
    response = requests.get(url, params=params, timeout=15)
    response.raise_for_status()
    return response.json().get("feeds", [])


def safe_float(value):
    try:
        if value is None:
            return None
        f = float(value)
        if math.isnan(f) or math.isinf(f):
            return None
        return f
    except (ValueError, TypeError):
        return None


def sync_channel_1():
    feeds = fetch_thingspeak_feeds(TS_CHANNEL_1_ID, TS_READ_KEY_1)
    inserted = 0
    for feed in feeds:
        entry_id = feed.get("entry_id")
        if entry_id is None:
            continue
        execute_sql(
            """
            INSERT OR IGNORE INTO channel1_readings
            (entry_id, created_at, aht_temp, bmp_temp, dht_temp, aht_hum, dht_hum, bmp_pres, bmp_alt)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                entry_id,
                feed.get("created_at"),
                safe_float(feed.get("field1")),
                safe_float(feed.get("field2")),
                safe_float(feed.get("field3")),
                safe_float(feed.get("field4")),
                safe_float(feed.get("field5")),
                safe_float(feed.get("field6")),
                safe_float(feed.get("field7")),
            ],
        )
        inserted += 1
    return inserted


def sync_channel_2():
    feeds = fetch_thingspeak_feeds(TS_CHANNEL_2_ID, TS_READ_KEY_2)
    inserted = 0
    for feed in feeds:
        entry_id = feed.get("entry_id")
        if entry_id is None:
            continue
        execute_sql(
            """
            INSERT OR IGNORE INTO channel2_readings
            (entry_id, created_at, aht2_temp, bmp2_temp, aht2_hum, bmp2_pres, bmp2_alt)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                entry_id,
                feed.get("created_at"),
                safe_float(feed.get("field1")),
                safe_float(feed.get("field2")),
                safe_float(feed.get("field3")),
                safe_float(feed.get("field4")),
                safe_float(feed.get("field5")),
            ],
        )
        inserted += 1
    return inserted


def main():
    c1_count = sync_channel_1()
    c2_count = sync_channel_2()
    print(f"Synced {c1_count} rows from Channel 1, {c2_count} rows from Channel 2")


if __name__ == "__main__":
    main()
