"""
Catapult → Snowflake  |  Streamlit App
=======================================
Deploy on Streamlit Community Cloud.
Set secrets in the Streamlit Cloud dashboard under Settings → Secrets:

[catapult]
api_token  = "YOUR_CATAPULT_TOKEN"
base_url   = "https://connect.catapultsports.com/api/v6"

[snowflake]
account    = "xy12345.ap-southeast-2"
user       = "your_user"
password   = "your_password"
warehouse  = "CATAPULT_WH"
database   = "YOUR_DATABASE"
role       = "SYSADMIN"           # optional
"""

import json
import time
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import requests
import streamlit as st
import snowflake.connector
import pandas as pd

# ── Region map (defined early — used by _creds() before sidebar renders) ────
CATAPULT_REGIONS = {
    "APAC (connect-au.catapultsports.com)":       "https://connect-au.catapultsports.com/api/v6",
    "EMEA (connect-eu.catapultsports.com)":       "https://connect-eu.catapultsports.com/api/v6",
    "US (connect-us.catapultsports.com)":         "https://connect-us.catapultsports.com/api/v6",
    "China (connect-cn.catapultsports-cn.com)":   "https://connect-cn.catapultsports-cn.com/api/v6",
}

# ── Page config ──────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Catapult → Snowflake",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Custom CSS ────────────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Mono:wght@400;500&family=Syne:wght@700;800&family=DM+Sans:wght@400;500&display=swap');

html, body, [class*="css"] {
    font-family: 'DM Sans', sans-serif;
}
h1, h2, h3 { font-family: 'Syne', sans-serif; }
code, pre, .stCode { font-family: 'DM Mono', monospace !important; }

/* Sidebar */
section[data-testid="stSidebar"] {
    background: #0d0d0d;
    border-right: 1px solid #222;
}
section[data-testid="stSidebar"] * { color: #e0e0e0 !important; }
section[data-testid="stSidebar"] .stTextInput input {
    background: #1a1a1a !important;
    border: 1px solid #333 !important;
    color: #e0e0e0 !important;
    font-family: 'DM Mono', monospace !important;
    font-size: 0.78rem !important;
}

/* Main area */
.main .block-container { padding-top: 2rem; max-width: 1100px; }

/* Header strip */
.hero {
    background: linear-gradient(135deg, #0a0a0a 0%, #111827 100%);
    border: 1px solid #1f2937;
    border-radius: 12px;
    padding: 2rem 2.5rem;
    margin-bottom: 2rem;
    position: relative;
    overflow: hidden;
}
.hero::before {
    content: '';
    position: absolute;
    top: -40px; right: -40px;
    width: 220px; height: 220px;
    background: radial-gradient(circle, rgba(249,115,22,0.15) 0%, transparent 70%);
    pointer-events: none;
}
.hero h1 {
    font-family: 'Syne', sans-serif;
    font-size: 2rem;
    font-weight: 800;
    color: #f97316;
    margin: 0 0 0.25rem 0;
}
.hero p { color: #9ca3af; margin: 0; font-size: 0.92rem; }

/* Metric cards */
.metric-row { display: flex; gap: 1rem; margin-bottom: 1.5rem; flex-wrap: wrap; }
.metric-card {
    flex: 1; min-width: 140px;
    background: #111827;
    border: 1px solid #1f2937;
    border-radius: 10px;
    padding: 1.1rem 1.4rem;
}
.metric-card .label {
    font-size: 0.72rem;
    font-family: 'DM Mono', monospace;
    color: #6b7280;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    margin-bottom: 0.4rem;
}
.metric-card .value {
    font-family: 'Syne', sans-serif;
    font-size: 1.8rem;
    font-weight: 700;
    color: #f97316;
    line-height: 1;
}
.metric-card .sub {
    font-size: 0.72rem;
    color: #6b7280;
    margin-top: 0.25rem;
}

/* Status badge */
.badge {
    display: inline-block;
    padding: 0.2rem 0.6rem;
    border-radius: 999px;
    font-size: 0.7rem;
    font-family: 'DM Mono', monospace;
    font-weight: 500;
}
.badge-ok  { background: #052e16; color: #4ade80; border: 1px solid #166534; }
.badge-err { background: #2d0a0a; color: #f87171; border: 1px solid #7f1d1d; }
.badge-run { background: #1c1917; color: #fb923c; border: 1px solid #92400e; }

/* Tabs */
.stTabs [data-baseweb="tab-list"] {
    gap: 0.5rem;
    border-bottom: 1px solid #1f2937;
}
.stTabs [data-baseweb="tab"] {
    font-family: 'DM Mono', monospace;
    font-size: 0.8rem;
    color: #6b7280 !important;
    padding: 0.5rem 1rem;
}
.stTabs [aria-selected="true"] {
    color: #f97316 !important;
    border-bottom: 2px solid #f97316 !important;
    background: transparent !important;
}

/* Button */
.stButton > button {
    background: #f97316;
    color: #000;
    border: none;
    font-family: 'Syne', sans-serif;
    font-weight: 700;
    font-size: 0.9rem;
    border-radius: 8px;
    padding: 0.6rem 1.8rem;
    transition: all 0.15s;
}
.stButton > button:hover { background: #ea6d0e; transform: translateY(-1px); }

/* Log box */
.log-box {
    background: #0a0a0a;
    border: 1px solid #1f2937;
    border-radius: 8px;
    padding: 1rem 1.2rem;
    font-family: 'DM Mono', monospace;
    font-size: 0.75rem;
    color: #9ca3af;
    max-height: 320px;
    overflow-y: auto;
    line-height: 1.7;
}
.log-info  { color: #9ca3af; }
.log-ok    { color: #4ade80; }
.log-warn  { color: #fb923c; }
.log-error { color: #f87171; }

/* Dataframe tweaks */
.stDataFrame { border-radius: 8px; overflow: hidden; }
</style>
""", unsafe_allow_html=True)


# ── Session-state credential helpers ─────────────────────────────────────────

def _creds() -> dict:
    """Return credentials dict, checking both possible session_state keys."""
    c = st.session_state.get("creds") or {}
    # Fallback: credentials may be stored flat in session_state by sidebar widgets
    if not c.get("sf_database"):
        c = {
            "cat_token":    st.session_state.get("sb_cat_token", ""),
            "cat_url":      CATAPULT_REGIONS.get(st.session_state.get("sb_cat_region", ""), ""),
            "sf_account":   st.session_state.get("sb_sf_account", ""),
            "sf_user":      st.session_state.get("sb_sf_user", ""),
            "sf_password":  st.session_state.get("sb_sf_password", ""),
            "sf_warehouse": st.session_state.get("sb_sf_warehouse", ""),
            "sf_database":  st.session_state.get("sb_sf_database", ""),
            "sf_role":      st.session_state.get("sb_sf_role", ""),
        }
    return c

SNOWFLAKE_RESERVED_DBS = {"SNOWFLAKE", "SNOWFLAKE_SAMPLE_DATA", "UTIL_DB"}

def _creds_ok() -> bool:
    c = _creds()
    db = c.get("sf_database", "").upper()
    if db in SNOWFLAKE_RESERVED_DBS:
        return False
    return bool(
        c.get("cat_token") and c.get("cat_url") and
        c.get("sf_account") and c.get("sf_user") and
        c.get("sf_password") and c.get("sf_warehouse") and db
    )

def get_sf_conn():
    c = _creds()
    kw = dict(
        account=c["sf_account"], user=c["sf_user"], password=c["sf_password"],
        warehouse=c["sf_warehouse"], database=c["sf_database"],
        schema="PUBLIC",
    )
    if c.get("sf_role"):
        kw["role"] = c["sf_role"]
    # Connect without specifying database first, then create if needed
    kw.pop("database", None)
    kw.pop("schema", None)
    conn = snowflake.connector.connect(**kw)
    cur = conn.cursor()
    cur.execute(f"USE WAREHOUSE {c['sf_warehouse']}")
    cur.execute(f"CREATE DATABASE IF NOT EXISTS {c['sf_database']}")
    cur.execute(f"USE DATABASE {c['sf_database']}")
    return conn

def sf_query(sql: str) -> pd.DataFrame:
    try:
        conn = get_sf_conn()
        return conn.cursor().execute(sql).fetch_pandas_all()
    except Exception as e:
        return pd.DataFrame({"error": [str(e)]})


# ── Catapult client ────────────────────────────────────────────────────────────
class CatapultClient:
    def __init__(self):
        c = _creds()
        self.base = c.get("cat_url", "https://connect-au.catapultsports.com/api/v6").rstrip("/")
        self.headers = {"Authorization": f"Bearer {c['cat_token']}", "Accept": "application/json"}

    def get(self, path, params=None) -> Any:
        r = requests.get(f"{self.base}/{path.lstrip('/')}", headers=self.headers,
                         params=params, timeout=30)
        r.raise_for_status()
        return r.json()

    def post(self, path, body: dict) -> Any:
        r = requests.post(f"{self.base}/{path.lstrip('/')}", headers=self.headers,
                          json=body, timeout=30)
        r.raise_for_status()
        return r.json()

    def get_athletes(self) -> list[dict]:
        """GET /athletes"""
        data = self.get("/athletes")
        return data if isinstance(data, list) else data.get("athletes", [])

    def get_activities(self, since: datetime, until: datetime) -> list[dict]:
        """GET /activities — the correct Catapult endpoint for sessions/activities"""
        params = {
            "start_time": int(since.timestamp()),
            "end_time":   int(until.timestamp()),
        }
        data = self.get("/activities", params=params)
        return data if isinstance(data, list) else data.get("activities", [])

    def get_parameters(self) -> list[dict]:
        """GET /parameters — all available parameters for this account"""
        data = self.get("/parameters")
        return data if isinstance(data, list) else data.get("parameters", [])

    def get_stats(self, activity_id: str, metric_api_keys: list[str]) -> list[dict]:
        """POST /stats — returns per-athlete per-period metrics for an activity"""
        body = {
            "filters": [
                {"name": "activity_id", "comparison": "=", "values": [activity_id]}
            ],
            "parameters": metric_api_keys,
            "group_by": ["athlete", "period"],
        }
        data = self.post("/stats", body)
        return data if isinstance(data, list) else data.get("stats", [])


# ── Metric field definitions ──────────────────────────────────────────────────
# (api_key, snowflake_column, display_label, group)
METRIC_FIELDS = [
    ("total_distance",      "TOTAL_DISTANCE_M",    "Total Distance (m)",         "📍 Distance"),
    ("hi_running_distance", "HI_DISTANCE_M",       "High-Intensity Distance (m)","📍 Distance"),
    ("sprint_distance",     "SPRINT_DISTANCE_M",   "Sprint Distance (m)",        "📍 Distance"),
    ("max_vel",             "MAX_SPEED_MS",        "Max Speed (m/s)",            "⚡ Speed"),
    ("avg_vel",             "AVG_SPEED_MS",        "Avg Speed (m/s)",            "⚡ Speed"),
    ("accel_load",          "ACCEL_LOAD",          "Accel Load",                 "📈 Load"),
    ("decel_load",          "DECEL_LOAD",          "Decel Load",                 "📈 Load"),
    ("accel_count",         "ACCEL_COUNT",         "Accel Count",                "📈 Load"),
    ("decel_count",         "DECEL_COUNT",         "Decel Count",                "📈 Load"),
    ("player_load",         "PLAYER_LOAD",         "Player Load",                "🏋 Player Load"),
    ("player_load_slow",    "PLAYER_LOAD_SLOW",    "Player Load (Slow)",         "🏋 Player Load"),
    ("hr_avg",              "HR_AVG_BPM",          "Avg Heart Rate (bpm)",       "❤️ Heart Rate"),
    ("hr_max",              "HR_MAX_BPM",          "Max Heart Rate (bpm)",       "❤️ Heart Rate"),
    ("hr_zone1",            "HR_ZONE1_SECS",       "HR Zone 1 (secs)",           "❤️ Heart Rate"),
    ("hr_zone2",            "HR_ZONE2_SECS",       "HR Zone 2 (secs)",           "❤️ Heart Rate"),
    ("hr_zone3",            "HR_ZONE3_SECS",       "HR Zone 3 (secs)",           "❤️ Heart Rate"),
    ("hr_zone4",            "HR_ZONE4_SECS",       "HR Zone 4 (secs)",           "❤️ Heart Rate"),
    ("hr_zone5",            "HR_ZONE5_SECS",       "HR Zone 5 (secs)",           "❤️ Heart Rate"),
]

# Lookup by api_key for fast access
METRIC_BY_API  = {m[0]: m for m in METRIC_FIELDS}
METRIC_BY_COL  = {m[1]: m for m in METRIC_FIELDS}
ALL_METRIC_COLS = [m[1] for m in METRIC_FIELDS]


def _ensure_activity_columns(cur, selected_cols: list[str]):
    """ADD COLUMN for any metric col that doesn't yet exist in ACTIVITY_PERIODS."""
    db = _creds()["sf_database"]
    for col in selected_cols:
        try:
            cur.execute(f"ALTER TABLE {db}.CATAPULT.ACTIVITY_PERIODS ADD COLUMN IF NOT EXISTS {col} FLOAT")
        except Exception:
            pass  # column already exists or unsupported syntax — safe to ignore


# ── Ingestion logic ───────────────────────────────────────────────────────────
def bootstrap(cur):
    c = _creds()
    db = c["sf_database"]
    cur.execute(f"USE WAREHOUSE {c['sf_warehouse']}")
    cur.execute(f"CREATE DATABASE IF NOT EXISTS {db}")
    cur.execute(f"USE DATABASE {db}")
    ddl = [
        f"CREATE SCHEMA IF NOT EXISTS {db}.CATAPULT_RAW",
        f"CREATE SCHEMA IF NOT EXISTS {db}.CATAPULT",
        f"""CREATE TABLE IF NOT EXISTS {db}.CATAPULT_RAW.SESSIONS (
            SESSION_ID VARCHAR, LOADED_AT TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP, RAW_JSON VARIANT)""",
        f"""CREATE TABLE IF NOT EXISTS {db}.CATAPULT_RAW.TEAMS (
            TEAM_ID VARCHAR, LOADED_AT TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP, RAW_JSON VARIANT)""",
        f"""CREATE TABLE IF NOT EXISTS {db}.CATAPULT_RAW.ACTIVITY (
            SESSION_ID VARCHAR, ATHLETE_ID VARCHAR,
            LOADED_AT TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP, RAW_JSON VARIANT)""",
        f"""CREATE TABLE IF NOT EXISTS {db}.CATAPULT.SESSIONS (
            SESSION_ID VARCHAR PRIMARY KEY, SESSION_NAME VARCHAR, TEAM_ID VARCHAR,
            SPORT VARCHAR, START_TIME TIMESTAMP_NTZ, END_TIME TIMESTAMP_NTZ,
            DURATION_SECS NUMBER, LOADED_AT TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP)""",
        f"""CREATE TABLE IF NOT EXISTS {db}.CATAPULT.TEAMS (
            TEAM_ID VARCHAR PRIMARY KEY, TEAM_NAME VARCHAR, SPORT VARCHAR,
            COUNTRY VARCHAR, LOADED_AT TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP)""",
        f"""CREATE TABLE IF NOT EXISTS {db}.CATAPULT.ATHLETES (
            ATHLETE_ID VARCHAR, SESSION_ID VARCHAR, FIRST_NAME VARCHAR,
            LAST_NAME VARCHAR, JERSEY_NUMBER VARCHAR, POSITION VARCHAR,
            LOADED_AT TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (ATHLETE_ID, SESSION_ID))""",
        f"""CREATE TABLE IF NOT EXISTS {db}.CATAPULT.ACTIVITY_PERIODS (
            SESSION_ID VARCHAR NOT NULL, ATHLETE_ID VARCHAR NOT NULL,
            PERIOD_ID  VARCHAR NOT NULL, START_TIME TIMESTAMP_NTZ,
            END_TIME   TIMESTAMP_NTZ,
            LOADED_AT  TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (SESSION_ID, ATHLETE_ID, PERIOD_ID))""",
    ]
    for s in ddl:
        cur.execute(s)


def merge_raw(cur, table, pk_col, pk_val, raw):
    db = _creds()["sf_database"]
    cur.execute(f"""
        MERGE INTO {db}.CATAPULT_RAW.{table} t
        USING (SELECT %s::VARCHAR AS id, PARSE_JSON(%s) AS j) s ON t.{pk_col} = s.id
        WHEN MATCHED THEN UPDATE SET RAW_JSON=s.j, LOADED_AT=CURRENT_TIMESTAMP
        WHEN NOT MATCHED THEN INSERT ({pk_col}, RAW_JSON) VALUES (s.id, s.j)
    """, (pk_val, json.dumps(raw)))


def merge_team(cur, t):
    db = _creds()["sf_database"]
    cur.execute(f"""
        MERGE INTO {db}.CATAPULT.TEAMS tgt USING (SELECT %s AS ID) src ON tgt.TEAM_ID=src.ID
        WHEN MATCHED THEN UPDATE SET TEAM_NAME=%s,SPORT=%s,COUNTRY=%s,LOADED_AT=CURRENT_TIMESTAMP
        WHEN NOT MATCHED THEN INSERT (TEAM_ID,TEAM_NAME,SPORT,COUNTRY) VALUES (%s,%s,%s,%s)
    """, (t.get("id"), t.get("name"), t.get("sport"), t.get("country"),
          t.get("id"), t.get("name"), t.get("sport"), t.get("country")))


def merge_session(cur, s):
    db = _creds()["sf_database"]
    cur.execute(f"""
        MERGE INTO {db}.CATAPULT.SESSIONS tgt USING (SELECT %s AS ID) src ON tgt.SESSION_ID=src.ID
        WHEN MATCHED THEN UPDATE SET SESSION_NAME=%s,TEAM_ID=%s,SPORT=%s,
            START_TIME=%s::TIMESTAMP_NTZ,END_TIME=%s::TIMESTAMP_NTZ,
            DURATION_SECS=%s,LOADED_AT=CURRENT_TIMESTAMP
        WHEN NOT MATCHED THEN INSERT (SESSION_ID,SESSION_NAME,TEAM_ID,SPORT,START_TIME,END_TIME,DURATION_SECS)
            VALUES (%s,%s,%s,%s,%s::TIMESTAMP_NTZ,%s::TIMESTAMP_NTZ,%s)
    """, (s.get("id"), s.get("name"), s.get("team_id"), s.get("sport"),
          s.get("start_time"), s.get("end_time"), s.get("duration"),
          s.get("id"), s.get("name"), s.get("team_id"), s.get("sport"),
          s.get("start_time"), s.get("end_time"), s.get("duration")))


def merge_athlete(cur, sid, a):
    db = _creds()["sf_database"]
    cur.execute(f"""
        MERGE INTO {db}.CATAPULT.ATHLETES tgt
        USING (SELECT %s AS AID, %s AS SID) src ON tgt.ATHLETE_ID=src.AID AND tgt.SESSION_ID=src.SID
        WHEN MATCHED THEN UPDATE SET FIRST_NAME=%s,LAST_NAME=%s,
            JERSEY_NUMBER=%s,POSITION=%s,LOADED_AT=CURRENT_TIMESTAMP
        WHEN NOT MATCHED THEN INSERT (ATHLETE_ID,SESSION_ID,FIRST_NAME,LAST_NAME,JERSEY_NUMBER,POSITION)
            VALUES (%s,%s,%s,%s,%s,%s)
    """, (a.get("id"), sid, a.get("first_name"), a.get("last_name"),
          str(a.get("jersey_number", "")), a.get("position"),
          a.get("id"), sid, a.get("first_name"), a.get("last_name"),
          str(a.get("jersey_number", "")), a.get("position")))


def merge_period(cur, sid: str, aid: str, p: dict, sf_cols: list[str], api_keys: list[str]):
    """Upsert one activity period with fully dynamic columns from live API parameters."""
    db  = _creds()["sf_database"]
    pid = p.get("id") or p.get("period_id") or "ALL"

    # Build col→value pairs for selected metrics
    active_cols = []
    active_vals = []
    for sf_col, api_key in zip(sf_cols, api_keys):
        val = p.get(api_key)
        if val is not None:
            active_cols.append(sf_col)
            active_vals.append(val)

    base_params = (sid, aid, pid, p.get("start_time"), p.get("end_time"))

    if not active_cols:
        cur.execute(f"""
            MERGE INTO {db}.CATAPULT.ACTIVITY_PERIODS tgt
            USING (SELECT %s SID, %s AID, %s PID) src
              ON tgt.SESSION_ID=src.SID AND tgt.ATHLETE_ID=src.AID AND tgt.PERIOD_ID=src.PID
            WHEN MATCHED THEN UPDATE SET LOADED_AT=CURRENT_TIMESTAMP
            WHEN NOT MATCHED THEN INSERT (SESSION_ID,ATHLETE_ID,PERIOD_ID,START_TIME,END_TIME)
                VALUES (%s,%s,%s,%s::TIMESTAMP_NTZ,%s::TIMESTAMP_NTZ)
        """, (sid, aid, pid, *base_params))
        return

    set_clause  = ", ".join(f"{c}=%s" for c in active_cols) + ", LOADED_AT=CURRENT_TIMESTAMP"
    ins_cols    = "SESSION_ID,ATHLETE_ID,PERIOD_ID,START_TIME,END_TIME," + ",".join(active_cols)
    ins_vals    = "%s,%s,%s,%s::TIMESTAMP_NTZ,%s::TIMESTAMP_NTZ," + ",".join(["%s"] * len(active_cols))

    cur.execute(f"""
        MERGE INTO {db}.CATAPULT.ACTIVITY_PERIODS tgt
        USING (SELECT %s SID, %s AID, %s PID) src
          ON tgt.SESSION_ID=src.SID AND tgt.ATHLETE_ID=src.AID AND tgt.PERIOD_ID=src.PID
        WHEN MATCHED THEN UPDATE SET {set_clause}
        WHEN NOT MATCHED THEN INSERT ({ins_cols}) VALUES ({ins_vals})
    """, (sid, aid, pid, *active_vals,
          *base_params, *active_vals))


def run_ingestion(since: datetime, until: datetime, selected_metrics: list[str], selected_api_keys: list[str], log_fn):
    client = CatapultClient()
    conn = get_sf_conn()
    cur = conn.cursor()
    db = _creds()["sf_database"]

    # ── Debug: log exactly what credentials are active ──
    c_debug = _creds()
    log_fn("info", f"Bootstrapping schemas & tables… (db={c_debug.get('sf_database')!r}, account={c_debug.get('sf_account')!r})")
    if not c_debug.get("sf_database"):
        raise ValueError(f"sf_database is empty — session_state keys present: {list(st.session_state.keys())}")
    bootstrap(cur)

    if selected_metrics:
        _ensure_activity_columns(cur, selected_metrics)
        log_fn("info", f"  Metric columns enabled: {', '.join(selected_metrics)}")
    else:
        log_fn("warn", "  ⚠ No metrics selected — only base columns will be written")

    # selected_api_keys passed in directly from live /parameters fetch

    # ── Athletes ──────────────────────────────────────────────────────────────
    log_fn("info", "Fetching athletes from Catapult…")
    athletes = client.get_athletes()
    log_fn("info", f"  {len(athletes)} athletes found")
    athlete_map = {}  # id → record
    for a in athletes:
        athlete_map[a["id"]] = a
        merge_raw(cur, "TEAMS", "TEAM_ID", a["id"], a)   # reuse raw teams table for athlete raw
    conn.commit()

    # ── Activities (sessions) ─────────────────────────────────────────────────
    log_fn("info", f"Fetching activities {since.date()} → {until.date()}…")
    activities = client.get_activities(since, until)
    log_fn("info", f"  {len(activities)} activities found")

    stats = {"sessions": 0, "athletes": 0, "periods": 0}

    for i, activity in enumerate(activities):
        aid = activity.get("id") or activity.get("activity_id")
        name = activity.get("name") or activity.get("activity_name", "")
        log_fn("info", f"  [{i+1}/{len(activities)}] {aid} — {name}")

        # Store raw activity JSON
        merge_raw(cur, "SESSIONS", "SESSION_ID", aid, activity)

        # Map activity → session table
        session_row = {
            "id":         aid,
            "name":       name,
            "team_id":    activity.get("owner_id") or activity.get("team_id", ""),
            "sport":      activity.get("sport", ""),
            "start_time": datetime.fromtimestamp(activity["start_time"], tz=timezone.utc).isoformat()
                          if activity.get("start_time") else None,
            "end_time":   datetime.fromtimestamp(activity["end_time"], tz=timezone.utc).isoformat()
                          if activity.get("end_time") else None,
            "duration":   activity.get("duration"),
        }
        merge_session(cur, session_row)
        stats["sessions"] += 1

        # ── Stats (athlete × period metrics) ─────────────────────────────────
        if selected_api_keys:
            try:
                stat_rows = client.get_stats(aid, selected_api_keys)
            except Exception as e:
                log_fn("warn", f"    Stats fetch failed: {e}")
                stat_rows = []
        else:
            stat_rows = []

        seen_athletes = set()
        for row in stat_rows:
            athlete_id   = row.get("athlete_id", "")
            athlete_name = row.get("athlete_name", "")
            period_id    = row.get("period_id") or "ALL"

            # Upsert athlete
            if athlete_id not in seen_athletes:
                parts = athlete_name.split(" ", 1)
                a_row = {
                    "id":            athlete_id,
                    "first_name":    parts[0] if parts else "",
                    "last_name":     parts[1] if len(parts) > 1 else "",
                    "jersey_number": "",
                    "position":      "",
                }
                merge_athlete(cur, aid, a_row)
                seen_athletes.add(athlete_id)
                stats["athletes"] += 1

            # Map API keys → period dict
            period_data = {"id": period_id}
            for api_key, sf_col, *_ in METRIC_FIELDS:
                if api_key in selected_api_keys:
                    # Catapult stats uses prefixed keys e.g. total_player_load
                    period_data[api_key] = row.get(api_key) or row.get(f"total_{api_key}")

            period_data["start_time"] = datetime.fromtimestamp(row["start_time"], tz=timezone.utc).isoformat() if row.get("start_time") else None
            period_data["end_time"]   = datetime.fromtimestamp(row["end_time"],   tz=timezone.utc).isoformat() if row.get("end_time")   else None

            merge_period(cur, aid, athlete_id, period_data, selected_metrics, selected_api_keys)
            stats["periods"] += 1

        conn.commit()

    log_fn("ok", f"✅ Done — {stats['sessions']} activities, {stats['athletes']} athletes, {stats['periods']} stat rows loaded")
    return stats



# ── Sidebar — credentials + connection ───────────────────────────────────────
if "creds" not in st.session_state:
    st.session_state["creds"] = {}

with st.sidebar:
    st.markdown("### ⚡ Catapult → Snowflake")
    st.markdown("---")

    # ── Catapult credentials ──────────────────────────────────────────────────
    st.markdown("**🏃 Catapult Cloud**")

    cat_region = st.selectbox(
        "Region",
        options=list(CATAPULT_REGIONS.keys()),
        index=0,
        key="sb_cat_region",
    )
    cat_token = st.text_input(
        "API Token",
        type="password",
        placeholder="Paste your Catapult token…",
        key="sb_cat_token",
    )

    st.markdown("---")

    # ── Snowflake credentials ─────────────────────────────────────────────────
    st.markdown("**❄️ Snowflake**")

    sf_account   = st.text_input("Account",   placeholder="xy12345.ap-southeast-2", key="sb_sf_account")
    sf_user      = st.text_input("User",      placeholder="your_user",              key="sb_sf_user")
    sf_password  = st.text_input("Password",  type="password",                      key="sb_sf_password")
    sf_warehouse = st.text_input("Warehouse", placeholder="CATAPULT_WH",            key="sb_sf_warehouse")
    sf_database  = st.text_input(
        "Database",
        placeholder="e.g. CATAPULT_DB",
        help="Name of YOUR database — not 'SNOWFLAKE'. Will be created if it doesn\'t exist.",
        key="sb_sf_database",
    )
    if st.session_state.get("sb_sf_database","").upper() in {"SNOWFLAKE","SNOWFLAKE_SAMPLE_DATA"}:
        st.error("⚠️ 'SNOWFLAKE' is a reserved system database. Enter your own database name, e.g. CATAPULT_DB")
    sf_role      = st.text_input("Role (optional)", placeholder="SYSADMIN",         key="sb_sf_role")

    st.markdown("")

    connect_btn = st.button("🔌 Save & Test Connection", use_container_width=True)

    conn_status = st.empty()

    if connect_btn:
        if not cat_token:
            conn_status.error("Catapult API token is required.")
        elif not all([sf_account, sf_user, sf_password, sf_warehouse, sf_database]):
            conn_status.error("All Snowflake fields (except Role) are required.")
        elif sf_database.upper() in {"SNOWFLAKE", "SNOWFLAKE_SAMPLE_DATA", "UTIL_DB"}:
            conn_status.error(f"'{sf_database}' is a reserved Snowflake system database. Please enter your own database name, e.g. CATAPULT_DB")
        else:
            # Save to session state
            st.session_state["creds"] = {
                "cat_token":    cat_token,
                "cat_url":      CATAPULT_REGIONS[cat_region],
                "sf_account":   sf_account,
                "sf_user":      sf_user,
                "sf_password":  sf_password,
                "sf_warehouse": sf_warehouse,
                "sf_database":  sf_database,
                "sf_role":      sf_role,
            }
            # Test Snowflake connection
            try:
                test_conn = get_sf_conn()
                test_conn.cursor().execute("SELECT CURRENT_TIMESTAMP").fetchone()
                test_conn.close()
                conn_status.success("✅ Connected to Snowflake!")
            except Exception as e:
                conn_status.error(f"Snowflake connection failed: {e}")
                st.session_state["creds"] = {}

            # Test Catapult token
            if _creds_ok():
                try:
                    r = requests.get(
                        CATAPULT_REGIONS[cat_region].replace("/api/v6", "/api/v6/teams"),
                        headers={"Authorization": f"Bearer {cat_token}", "Accept": "application/json"},
                        timeout=10,
                    )
                    r.raise_for_status()
                    conn_status.success("✅ Both connections verified!")
                except Exception as e:
                    conn_status.warning(f"Snowflake OK but Catapult check failed: {e}")

    # Status indicator
    st.markdown("")
    if _creds_ok():
        c = _creds()
        st.markdown(f"""
        <div style='font-family:DM Mono,monospace;font-size:0.7rem;
                    background:#052e16;border:1px solid #166534;
                    border-radius:8px;padding:0.7rem 1rem;line-height:1.9;color:#86efac'>
        <b style='color:#4ade80'>● Ready</b><br>
        {c.get("sf_account","")}<br>
        {c.get("sf_database","")}.CATAPULT<br>
        <span style='color:#4ade80'>{cat_region.split("(")[0].strip()}</span>
        </div>
        """, unsafe_allow_html=True)
    else:
        st.markdown("""
        <div style='font-family:DM Mono,monospace;font-size:0.7rem;
                    background:#1c1917;border:1px solid #44403c;
                    border-radius:8px;padding:0.7rem 1rem;line-height:1.9;color:#a8a29e'>
        <b style='color:#fb923c'>● Not connected</b><br>
        Fill in credentials above<br>and click Save &amp; Test.
        </div>
        """, unsafe_allow_html=True)


# ── Hero ──────────────────────────────────────────────────────────────────────
st.markdown("""
<div class="hero">
  <h1>⚡ Catapult → Snowflake</h1>
  <p>Ingest sessions, teams & GPS/activity data from Catapult Cloud into Snowflake</p>
</div>
""", unsafe_allow_html=True)

# ── Tabs ──────────────────────────────────────────────────────────────────────
tab_run, tab_data, tab_history = st.tabs(["▶  Run Ingestion", "📊  Data Viewer", "📋  Run History"])


# ════════════════════════════════════════════════════════════════════════════
# TAB 1 — Run Ingestion
# ════════════════════════════════════════════════════════════════════════════
with tab_run:
    st.markdown("#### Date Range")
    col1, col2 = st.columns(2)
    with col1:
        since_date = st.date_input("From", value=datetime.now().date() - timedelta(days=7))
    with col2:
        until_date = st.date_input("To", value=datetime.now().date())

    # ── Metrics selector — live from API ────────────────────────────────────
    st.markdown("#### Parameters to Ingest")
    st.caption("Loaded from your Catapult account via `GET /parameters`. Choose which fields get written to `CATAPULT.ACTIVITY_PERIODS`.")

    # Fetch parameters from API (cached per session)
    if "catapult_parameters" not in st.session_state and _creds_ok():
        with st.spinner("Fetching available parameters from Catapult…"):
            try:
                params_raw = CatapultClient().get_parameters()
                st.session_state["catapult_parameters"] = params_raw
            except Exception as e:
                st.session_state["catapult_parameters"] = []
                st.warning(f"Could not fetch parameters: {e}")

    params_raw = st.session_state.get("catapult_parameters", [])

    if st.button("🔄 Refresh Parameters", key="refresh_params"):
        st.session_state.pop("catapult_parameters", None)
        st.rerun()

    selected_metrics: list[str] = []   # SF column names
    selected_api_keys: list[str] = []  # Catapult api_name keys

    if not params_raw:
        st.info("Save & Test your connection in the sidebar to load available parameters.")
    else:
        # Build a clean list: each param has at minimum "name" and optionally "category"
        # Group by category if available, else show flat list
        grouped: dict[str, list] = {}
        for p in params_raw:
            cat = p.get("category") or p.get("type") or "Other"
            grouped.setdefault(cat, []).append(p)

        # Search + global controls
        col_search, col_all, col_count = st.columns([3, 1, 1])
        with col_search:
            search_term = st.text_input("🔍 Search parameters", placeholder="e.g. speed, distance, heart…", key="param_search", label_visibility="collapsed")
        with col_all:
            select_all_global = st.checkbox("Select all", value=False, key="select_all_global")
        with col_count:
            st.markdown(f"<span style='font-family:DM Mono,monospace;font-size:0.75rem;color:#6b7280'>{len(params_raw)} available</span>", unsafe_allow_html=True)

        st.markdown("")

        # Filter grouped params by search term
        search_lower = search_term.strip().lower()
        filtered_grouped: dict[str, list] = {}
        for group_name, params in grouped.items():
            matched = [
                p for p in params
                if not search_lower
                or search_lower in (p.get("display_name") or p.get("label") or p.get("name", "")).lower()
                or search_lower in (p.get("name", "")).lower()
                or search_lower in group_name.lower()
            ]
            if matched:
                filtered_grouped[group_name] = matched

        total_filtered = sum(len(v) for v in filtered_grouped.values())

        if search_lower and not filtered_grouped:
            st.info(f"No parameters matching '{search_term}'")
        elif search_lower:
            st.caption(f"{total_filtered} parameter{'s' if total_filtered != 1 else ''} matching '{search_term}'")

        # If "Select all" toggled on, pre-set all param keys in session_state
        if select_all_global:
            for p in params_raw:
                api_name = p.get("name") or p.get("parameter_name", "")
                sk = f"pcheck_{api_name}"
                if not st.session_state.get(sk):
                    st.session_state[sk] = True

        # Render filtered groups in columns
        group_names = list(filtered_grouped.keys())
        num_cols = min(max(len(group_names), 1), 3)
        cols = st.columns(num_cols)

        seen_param_keys = set()  # deduplicate params that appear in multiple groups
        for i, (group_name, params) in enumerate(filtered_grouped.items()):
            with cols[i % num_cols]:
                st.markdown(f"**{group_name}**")
                grp_key = f"grp_all_{group_name}"
                group_all = st.checkbox("All", value=False, key=grp_key)
                if group_all:
                    for p in params:
                        api_name = p.get("name") or p.get("parameter_name", "")
                        if api_name:
                            st.session_state[f"pcheck_{api_name}"] = True

                for p in params:
                    api_name = p.get("name") or p.get("parameter_name", "")
                    if not api_name or api_name in seen_param_keys:
                        continue
                    seen_param_keys.add(api_name)
                    label  = p.get("display_name") or p.get("label") or api_name
                    sf_col = "PARAM_" + api_name.upper().replace(" ", "_").replace("-", "_")[:50]
                    checked = st.checkbox(label, key=f"pcheck_{api_name}")
                    if checked:
                        selected_metrics.append(sf_col)
                        selected_api_keys.append(api_name)

        # Store selected api keys in session for run_ingestion
        st.session_state["selected_api_keys"] = selected_api_keys

    # Summary pill
    n_sel = len(selected_metrics)
    n_total = len(METRIC_FIELDS)
    pill_color = "#4ade80" if n_sel > 0 else "#f87171"
    st.markdown(
        f'<span style="font-family:DM Mono,monospace;font-size:0.75rem;'
        f'background:#111827;border:1px solid #1f2937;border-radius:999px;'
        f'padding:0.25rem 0.8rem;color:{pill_color}">'
        f'{n_sel} / {n_total} metrics selected</span>',
        unsafe_allow_html=True,
    )

    st.markdown("")

    run_btn = st.button(
        "⚡ Run Ingestion Now",
        disabled=not _creds_ok(),
    )

    log_placeholder = st.empty()

    if run_btn:
        if n_sel == 0:
            st.warning("No metrics selected — only base columns (session, athlete, period IDs) will be written.")

        log_lines = []

        def add_log(level, msg):
            ts = datetime.now().strftime("%H:%M:%S")
            cls = {"info": "log-info", "ok": "log-ok", "warn": "log-warn", "error": "log-error"}.get(level, "log-info")
            log_lines.append(f'<span class="{cls}">[{ts}] {msg}</span>')
            log_placeholder.markdown(
                '<div class="log-box">' + "<br>".join(log_lines) + "</div>",
                unsafe_allow_html=True,
            )

        since = datetime.combine(since_date, datetime.min.time()).replace(tzinfo=timezone.utc)
        until = datetime.combine(until_date, datetime.max.time()).replace(tzinfo=timezone.utc)

        try:
            api_keys = st.session_state.get("selected_api_keys", [])
            stats = run_ingestion(since, until, selected_metrics, api_keys, add_log)
            st.success(
                f"✅ Ingestion complete — {stats['sessions']} activities, "
                f"{stats['athletes']} athletes, {stats['periods']} stat rows "
                f"({len(api_keys)} parameters)"
            )
        except Exception as e:
            add_log("error", f"❌ {e}")
            st.error(f"Ingestion failed: {e}")


# ════════════════════════════════════════════════════════════════════════════
# TAB 2 — Data Viewer
# ════════════════════════════════════════════════════════════════════════════
with tab_data:
    if not _creds_ok():
        st.info("Configure secrets to view data.")
    else:
        # Row count metrics
        counts = {}
        tables = {
            "Sessions": "CATAPULT.SESSIONS",
            "Teams": "CATAPULT.TEAMS",
            "Athletes": "CATAPULT.ATHLETES",
            "Activity Periods": "CATAPULT.ACTIVITY_PERIODS",
        }
        for label, tbl in tables.items():
            df = sf_query(f"SELECT COUNT(*) AS N FROM {tbl}")
            counts[label] = int(df.iloc[0, 0]) if "error" not in df.columns else "—"

        metric_html = '<div class="metric-row">'
        for label, val in counts.items():
            metric_html += f"""
            <div class="metric-card">
                <div class="label">{label}</div>
                <div class="value">{val if isinstance(val, str) else f"{val:,}"}</div>
                <div class="sub">rows</div>
            </div>"""
        metric_html += "</div>"
        st.markdown(metric_html, unsafe_allow_html=True)

        st.markdown("---")

        # Table previews
        entity = st.selectbox("Preview table", list(tables.keys()))
        limit = st.slider("Rows to show", 10, 200, 50)
        df_preview = sf_query(f"SELECT * FROM {tables[entity]} LIMIT {limit}")
        if "error" in df_preview.columns:
            st.error(df_preview.iloc[0, 0])
        else:
            st.dataframe(df_preview, use_container_width=True)
            st.caption(f"Showing {len(df_preview)} rows from `{tables[entity]}`")


# ════════════════════════════════════════════════════════════════════════════
# TAB 3 — Run History (Snowflake Task history)
# ════════════════════════════════════════════════════════════════════════════
with tab_history:
    if not _creds_ok():
        st.info("Configure secrets to view run history.")
    else:
        st.markdown("#### Snowflake Task Run History")
        st.caption("Requires `CATAPULT_MGMT.DAILY_CATAPULT_LOAD` task to be deployed.")

        df_hist = sf_query("""
            SELECT
                NAME,
                STATE,
                SCHEDULED_TIME,
                COMPLETED_TIME,
                DATEDIFF('second', SCHEDULED_TIME, COMPLETED_TIME) AS DURATION_SECS,
                RETURN_VALUE,
                ERROR_MESSAGE
            FROM TABLE(
                INFORMATION_SCHEMA.TASK_HISTORY(
                    SCHEDULED_TIME_RANGE_START => DATEADD('day', -30, CURRENT_TIMESTAMP),
                    TASK_NAME => 'DAILY_CATAPULT_LOAD'
                )
            )
            ORDER BY SCHEDULED_TIME DESC
            LIMIT 50
        """)

        if "error" in df_hist.columns:
            st.warning("Could not fetch task history. Is the task deployed?")
            st.code(df_hist.iloc[0, 0])
        elif df_hist.empty:
            st.info("No task runs found in the last 30 days.")
        else:
            # Colour-code state
            def style_state(val):
                if val == "SUCCEEDED":
                    return "background-color:#052e16;color:#4ade80"
                elif val == "FAILED":
                    return "background-color:#2d0a0a;color:#f87171"
                return "background-color:#1c1917;color:#fb923c"

            st.dataframe(
                df_hist.style.applymap(style_state, subset=["STATE"]),
                use_container_width=True
            )

        st.markdown("---")
        st.markdown("#### Recent Loads (by LOADED_AT)")
        df_recent = sf_query("""
            SELECT
                DATE_TRUNC('hour', LOADED_AT) AS LOAD_HOUR,
                COUNT(*) AS SESSIONS_LOADED
            FROM CATAPULT.SESSIONS
            GROUP BY 1
            ORDER BY 1 DESC
            LIMIT 24
        """)
        if "error" not in df_recent.columns and not df_recent.empty:
            st.bar_chart(df_recent.set_index("LOAD_HOUR")["SESSIONS_LOADED"])
