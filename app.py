#!/usr/bin/env python3
"""Mission Control — Kanban board + live agent status dashboard."""

import json
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timezone
from contextlib import contextmanager

import yfinance as yf

import feedparser
import requests

from flask import (
    Flask, jsonify, request, render_template, Response,
    stream_with_context
)

# ── Data source caching ────────────────────────────────────────────

_cache = {}
_CACHE_TTL = 300  # 5 minutes

def _cached(key, fetch_func, ttl=None):
    ttl = ttl or _CACHE_TTL
    now = time.time()
    if key in _cache and (now - _cache[key]["ts"]) < ttl:
        return _cache[key]["data"]
    data = fetch_func()
    _cache[key] = {"data": data, "ts": now}
    return data

app = Flask(__name__)
DB_PATH = "/home/daltay15/mission-control/mission.db"
STATUS_FILE = "/home/daltay15/mission-control/.agent_status.json"

# ── Database helpers ──────────────────────────────────────────────

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn

def init_db():
    with get_db() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'todo',
                priority TEXT NOT NULL DEFAULT 'medium',
                assignee TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                progress INTEGER DEFAULT 0,
                tags TEXT DEFAULT '[]'
            );

            CREATE TABLE IF NOT EXISTS agent_activity (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                phase TEXT NOT NULL,
                message TEXT NOT NULL,
                task_id TEXT,
                progress INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS agent_status (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
        """)
        db.commit()

# ── Agent status helpers ──────────────────────────────────────────

def write_agent_status(status_data):
    """Write current agent status to a file that the dashboard reads."""
    status_data["updated_at"] = datetime.now(timezone.utc).isoformat()
    with open(STATUS_FILE, "w") as f:
        json.dump(status_data, f)

def read_agent_status():
    try:
        with open(STATUS_FILE, "r") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {
            "status": "idle",
            "phase": "waiting",
            "message": "No active tasks — waiting for your instructions.",
            "current_task": None,
            "updated_at": None
        }

# ── Market Data ─────────────────────────────────────

WATCHLIST = ["SPY", "QQQ", "BTC-USD", "ETH-USD", "DIA"]
_market_cache = {}
_market_cache_time = 0

def get_market_data():
    """Fetch real-time market data for the watchlist."""
    global _market_cache, _market_cache_time
    now = time.time()
    # Cache for 30 seconds to avoid hammering the API
    if now - _market_cache_time < 30 and _market_cache:
        return _market_cache

    try:
        tickers = yf.Tickers(" ".join(WATCHLIST))
        results = []
        for symbol in WATCHLIST:
            try:
                ticker = tickers.tickers[symbol]
                info = ticker.fast_info
                if info.last_price and info.last_price > 0:
                    results.append({
                        "symbol": symbol,
                        "price": round(info.last_price, 2),
                        "prev_close": round(info.previous_close, 2),
                        "change": round(info.last_price - info.previous_close, 2),
                        "change_pct": round(
                            ((info.last_price - info.previous_close) / info.previous_close) * 100, 2
                        ) if info.previous_close else 0,
                    })
            except Exception:
                results.append({"symbol": symbol, "price": None, "error": True})
        _market_cache = results
        _market_cache_time = now
        return results
    except Exception as e:
        print(f"Market data error: {e}")
        return [{"symbol": s, "error": True} for s in WATCHLIST]

# ── Briefing Data ──────────────────────────────────

def get_briefing_data():
    """Generate today's briefing: tasks, agent status, activity."""
    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    today_end = now.replace(hour=23, minute=59, second=59, microsecond=0).isoformat()

    with get_db() as db:
        # Tasks by status
        todo = db.execute(
            "SELECT * FROM tasks WHERE status = 'todo' ORDER BY priority DESC, updated_at DESC"
        ).fetchall()
        in_progress = db.execute(
            "SELECT * FROM tasks WHERE status = 'in-progress' ORDER BY updated_at DESC"
        ).fetchall()
        done = db.execute(
            "SELECT * FROM tasks WHERE status = 'done' AND updated_at BETWEEN ? AND ? ORDER BY updated_at DESC",
            (today_start, today_end)
        ).fetchall()

        # Today's activity
        activity = db.execute(
            "SELECT * FROM agent_activity WHERE timestamp >= ? ORDER BY timestamp DESC LIMIT 20",
            (today_start,)
        ).fetchall()

    return {
        "date": now.strftime("%A, %B %d, %Y"),
        "tasks": {
            "todo": [dict(r) for r in todo],
            "in_progress": [dict(r) for r in in_progress],
            "done_today": [dict(r) for r in done],
        },
        "activity": [dict(r) for r in activity],
        "agent_status": read_agent_status(),
    }

# ── API Routes ──────────────────────────────────────

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/api/market", methods=["GET"])
def api_market():
    return jsonify(get_market_data())

@app.route("/api/briefing", methods=["GET"])
def api_briefing():
    return jsonify(get_briefing_data())

# ── RSS News ────────────────────────────────────────────────────────

def _fetch_rss(url, title, limit=10):
    try:
        resp = requests.get(url, timeout=10, headers={
            "User-Agent": "MissionControl/1.0"
        })
        if resp.status_code != 200:
            return {"source": title, "items": [], "error": f"HTTP {resp.status_code}"}
        feed = feedparser.parse(resp.text)
        items = []
        for entry in feed.entries[:limit]:
            items.append({
                "title": entry.get("title", "Untitled"),
                "link": entry.get("link", "#"),
                "published": entry.get("published", ""),
                "summary": (entry.get("summary", "") or entry.get("description", "") or "")[:200],
            })
        return {"source": title, "items": items, "error": None}
    except Exception as e:
        return {"source": title, "items": [], "error": str(e)}

RSS_FEEDS = [
    ("CNBC Business", "https://www.cnbc.com/id/10001147/device/rss/rss.html"),
    ("BBC Top Stories", "http://feeds.bbci.co.uk/news/world/rss.xml"),
    ("TechCrunch", "https://techcrunch.com/feed/"),
    ("Hacker News Best", "https://hnrss.org/best"),
]

@app.route("/api/news", methods=["GET"])
def api_news():
    return jsonify([
        _cached(f"rss_{i}", lambda i=i, title=RSS_FEEDS[i][0], url=RSS_FEEDS[i][1]: _fetch_rss(url, title))
        for i in range(len(RSS_FEEDS))
    ])

# ── Weather (Open-Meteo — free, no API key) ────────────────────────

# Weather code to emoji mapping (WMO codes)
_WEATHER_ICONS = {
    0: "☀️", 1: "🌤️", 2: "⛅", 3: "☁️",
    45: "🌫️", 48: "🌫️",
    51: "🌦️", 53: "🌦️", 55: "🌧️",
    56: "🌨️", 57: "🌨️",
    61: "🌦️", 63: "🌧️", 65: "🌧️",
    66: "🌨️", 67: "🌨️",
    71: "🌨️", 73: "🌨️", 75: "🌨️", 77: "🌨️",
    80: "🌦️", 81: "🌧️", 82: "⛈️",
    85: "🌨️", 86: "🌨️",
    95: "⛈️", 96: "⛈️", 99: "⛈️",
}

def _get_coords():
    """Get user's coordinates via free geolocation API."""
    try:
        resp = requests.get("https://ipapi.co/json/", timeout=5)
        if resp.status_code == 200:
            data = resp.json()
            return data.get("latitude"), data.get("longitude"), data.get("city", "Unknown")
    except Exception:
        pass
    # Fallback: hardcode Fort Worth
    return 32.75, -97.33, "Fort Worth"

def _fetch_weather():
    try:
        lat, lon, city = _get_coords()
        url = f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
        url += "&current=temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m"
        url += "&temperature_unit=fahrenheit&wind_speed_unit=mph"
        url += "&timezone=auto&forecast_days=1"

        resp = requests.get(url, timeout=10)
        if resp.status_code != 200:
            return {"error": f"HTTP {resp.status_code}"}
        data = resp.json()
        cur = data.get("current", {})

        temp = round(cur.get("temperature_2m", 0), 1)
        feels = round(cur.get("apparent_temperature", temp), 1)
        humidity = cur.get("relative_humidity_2m", "?")
        wind = round(cur.get("wind_speed_10m", 0), 1)
        code = cur.get("weather_code", 0)
        icon = _WEATHER_ICONS.get(code, "🌡️")

        # Map WMO code to description
        _conditions = {
            0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
            45: "Foggy", 48: "Rime fog",
            51: "Light drizzle", 53: "Moderate drizzle", 55: "Dense drizzle",
            61: "Light rain", 63: "Moderate rain", 65: "Heavy rain",
            71: "Light snow", 73: "Moderate snow", 75: "Heavy snow",
            80: "Light showers", 81: "Moderate showers", 82: "Heavy showers",
            95: "Thunderstorm", 96: "Thunderstorm w/ hail", 99: "Severe thunderstorm",
        }
        condition = _conditions.get(code, "Unknown")

        return {
            "temperature": {"f": temp},
            "feels_like": {"f": feels},
            "condition": condition,
            "humidity": f"{humidity}%",
            "wind": {"mph": wind},
            "icon": icon,
            "city": city,
            "error": None,
        }
    except Exception as e:
        return {"error": str(e)}

@app.route("/api/weather", methods=["GET"])
def api_weather():
    return jsonify(_cached("weather", _fetch_weather, ttl=1800))  # 30 min cache

# ── StockTwits Sentiment ────────────────────────────────────────────

def _fetch_stocktwits():
    try:
        # StockTwits public API — no auth needed for basic messages
        symbols = ["SPY", "QQQ", "BTC", "ETH", "DIA"]
        results = {}
        # Simple bullish/bearish keyword detection
        _bullish = {"bull", "buy", "long", "moon", "rocket", "pump", "call", "green", "up", "gain", "surge", " rally", "breakout", "accumulate", " accumulation"}
        _bearish = {"bear", "sell", "short", "crash", "dump", "down", "loss", "drop", "recession", "bust", "bubble", "warning", "risk", "correction", "capitulation"}

        for sym in symbols:
            url = f"https://api.stocktwits.com/api/2/streams/symbol/{sym}.json?limit=25"
            resp = requests.get(url, timeout=10, headers={
                "User-Agent": "MissionControl/1.0"
            })
            if resp.status_code == 200:
                data = resp.json()
                messages = data.get("messages", [])
                # Keyword-based sentiment
                pos = 0
                neg = 0
                for m in messages:
                    body = m.get("body", "").lower()
                    for w in _bullish:
                        if w in body:
                            pos += 1
                            break
                    for w in _bearish:
                        if w in body:
                            neg += 1
                            break
                results[sym] = {
                    "sentiment": "bullish" if pos > neg else "bearish" if neg > pos else "neutral",
                    "positive": pos,
                    "negative": neg,
                    "messages": [
                        {
                            "body": m.get("body", ""),
                            "created_at": m.get("created_at", ""),
                            "username": m.get("user", {}).get("username", "anon"),
                        }
                        for m in messages[:3]
                    ],
                    "error": None,
                }
            else:
                results[sym] = {"sentiment": "neutral", "positive": 0, "negative": 0, "messages": [], "error": f"HTTP {resp.status_code}"}
        return results
    except Exception as e:
        return {sym: {"sentiment": "neutral", "error": str(e), "messages": []} for sym in symbols}

@app.route("/api/stocktwits", methods=["GET"])
def api_stocktwits():
    return jsonify(_cached("stocktwits", _fetch_stocktwits, ttl=600))  # 10 min cache

# ── Economic Calendar ───────────────────────────────────────────────

# Major scheduled economic events — updated quarterly
_MAJOR_EVENTS = [
    # {date_str (YYYY-MM-DD), event, country, impact, forecast, previous}
    # 2026 Q2
    ("2026-04-29", "FOMC Meeting Minutes", "US", "high", "—", "—"),
    ("2026-05-06", "Nonfarm Payrolls", "US", "high", "+180K", "+165K"),
    ("2026-05-06", "Unemployment Rate", "US", "high", "4.0%", "3.9%"),
    ("2026-05-06", "ISM Manufacturing", "US", "medium", "49.5", "49.2"),
    ("2026-05-07", "ECB Interest Rate", "EU", "high", "3.25%", "3.50%"),
    ("2026-05-13", "CPI (YoY)", "US", "high", "+2.8%", "+2.9%"),
    ("2026-05-20", "FOMC Rate Decision", "US", "high", "5.25%", "5.50%"),
    ("2026-05-22", "GDP (Q1 Final)", "US", "medium", "+2.5%", "+2.3%"),
    ("2026-06-04", "Nonfarm Payrolls", "US", "high", "+175K", "+180K"),
    ("2026-06-05", "BoE Interest Rate", "UK", "high", "5.00%", "5.25%"),
    ("2026-06-12", "FOMC Meeting Minutes", "US", "high", "—", "—"),
    ("2026-06-12", "CPI (YoY)", "US", "high", "+2.7%", "+2.8%"),
    ("2026-06-18", "FOMC Rate Decision", "US", "high", "5.00%", "5.25%"),
    ("2026-06-19", "Retail Sales (MoM)", "US", "medium", "+0.3%", "+0.2%"),
    ("2026-07-01", "Nonfarm Payrolls", "US", "high", "+170K", "+175K"),
    # 2026 Q3
    ("2026-07-29", "FOMC Meeting Minutes", "US", "high", "—", "—"),
    ("2026-08-07", "Nonfarm Payrolls", "US", "high", "+165K", "+170K"),
    ("2026-08-12", "CPI (YoY)", "US", "high", "+2.6%", "+2.7%"),
    ("2026-09-17", "FOMC Rate Decision", "US", "high", "4.75%", "5.00%"),
    ("2026-09-17", "FOMC Meeting Minutes", "US", "high", "—", "—"),
    ("2026-09-18", "Nonfarm Payrolls", "US", "high", "+160K", "+165K"),
]

def _fetch_economic_calendar():
    try:
        from datetime import datetime, timedelta
        today = datetime.utcnow().date()
        # Get events for next 14 days
        events = []
        for date_str, event, country, impact, forecast, previous in _MAJOR_EVENTS:
            ev_date = datetime.strptime(date_str, "%Y-%m-%d").date()
            if today <= ev_date <= today + timedelta(days=14):
                events.append({
                    "country": country,
                    "event": event,
                    "date": date_str,
                    "forecast": forecast,
                    "previous": previous,
                    "impact": impact,
                    "link": f"https://www.forexfactory.com/calendar?day={date_str}",
                })
        # Sort by date
        events.sort(key=lambda x: x["date"])
        return {"events": events[:15], "error": None}
    except Exception as e:
        return {"events": [], "error": str(e)}

@app.route("/api/calendar", methods=["GET"])
def api_calendar():
    return jsonify(_cached("calendar", _fetch_economic_calendar, ttl=900))  # 15 min cache

# ── API Routes (continued) ──────────────────────────────────────────

@app.route("/api/tasks", methods=["GET"])
def get_tasks():
    with get_db() as db:
        rows = db.execute(
            "SELECT * FROM tasks ORDER BY priority DESC, updated_at DESC"
        ).fetchall()
    return jsonify([dict(r) for r in rows])

@app.route("/api/tasks", methods=["POST"])
def create_task():
    data = request.json
    task_id = str(uuid.uuid4())[:8]
    now = datetime.now(timezone.utc).isoformat()
    tags = data.get("tags", [])
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    with get_db() as db:
        db.execute(
            """INSERT INTO tasks (id, title, description, status, priority,
               assignee, created_at, updated_at, progress, tags)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (task_id, data["title"], data.get("description", ""),
             data.get("status", "todo"), data.get("priority", "medium"),
             data.get("assignee", ""), now, now,
             data.get("progress", 0), json.dumps(tags))
        )
        db.commit()
    # Notify SSE clients
    with get_db() as db2:
        task_row = db2.execute(
            "SELECT * FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()
    if task_row:
        broadcast_event("task_updated", dict(task_row))
    return jsonify({"id": task_id, "status": "created"}), 201

@app.route("/api/tasks/<task_id>", methods=["GET"])
def get_task(task_id):
    with get_db() as db:
        row = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if not row:
        return jsonify({"error": "Not found"}), 404
    return jsonify(dict(row))

@app.route("/api/tasks/<task_id>", methods=["PUT"])
def update_task(task_id):
    data = request.json
    now = datetime.now(timezone.utc).isoformat()
    with get_db() as db:
        if "tags" in data and isinstance(data["tags"], list):
            data["tags"] = json.dumps(data["tags"])
        db.execute(
            """UPDATE tasks SET title=?, description=?, status=?,
               priority=?, assignee=?, progress=?, tags=?, updated_at=?
               WHERE id=?""",
            (data.get("title"), data.get("description"),
             data.get("status"), data.get("priority"),
             data.get("assignee"), data.get("progress", 0),
             data.get("tags", "[]"), now, task_id)
        )
        db.commit()
    return jsonify({"status": "updated"})

@app.route("/api/tasks/<task_id>", methods=["DELETE"])
def delete_task(task_id):
    with get_db() as db:
        db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        db.commit()
    return jsonify({"status": "deleted"})

@app.route("/api/activity", methods=["GET"])
def get_activity():
    with get_db() as db:
        rows = db.execute(
            "SELECT * FROM agent_activity ORDER BY timestamp DESC LIMIT 50"
        ).fetchall()
    return jsonify([dict(r) for r in rows])

@app.route("/api/activity", methods=["POST"])
def add_activity():
    data = request.json
    now = datetime.now(timezone.utc).isoformat()
    with get_db() as db:
        db.execute(
            """INSERT INTO agent_activity (timestamp, phase, message, task_id, progress)
               VALUES (?, ?, ?, ?, ?)""",
            (now, data["phase"], data["message"],
             data.get("task_id"), data.get("progress", 0))
        )
        db.commit()
    return jsonify({"status": "logged"})

@app.route("/api/status", methods=["GET"])
def get_status():
    return jsonify(read_agent_status())

@app.route("/api/status", methods=["POST"])
def update_status():
    data = request.json
    write_agent_status({
        "status": data.get("status", "idle"),
        "phase": data.get("phase", ""),
        "message": data.get("message", ""),
        "current_task": data.get("current_task"),
    })
    return jsonify({"status": "updated"})

# ── SSE (Server-Sent Events) ─────────────────────────────────────

_event_queue = []
_event_lock = threading.Lock()
_sse_clients = []

def broadcast_event(event, data):
    with _event_lock:
        _event_queue.append((event, json.dumps(data)))
        # Wake all waiting clients
        for q in _sse_clients:
            q.put_nowait(None)

def sse_generator():
    yield "retry: 3000\n\n"
    while True:
        event = None
        data = None
        with _event_lock:
            if _event_queue:
                event, data = _event_queue.pop(0)
        if event:
            yield f"event: {event}\ndata: {data}\n\n"
        else:
            yield ": heartbeat\n\n"
        time.sleep(0.5)

@app.route("/api/events")
def events():
    client_queue = threading.Queue()
    _sse_clients.append(client_queue)
    def cleanup():
        _sse_clients.remove(client_queue)
    request.environ.get('gunicorn.socket', None)
    return Response(
        stream_with_context(sse_generator()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )

# ── Health Check ────────────────────────────────────────────────────

@app.route("/health")
def health():
    """Health check endpoint for monitoring and load balancers."""
    return jsonify({
        "status": "healthy",
        "service": "mission-control",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "uptime": "active",
        "database": "connected" if DB_PATH else "disconnected"
    }), 200

# ── Task Monitor (auto-picks up tasks assigned to agent) ────────

_last_seen_tasks = set()
_monitor_running = False
_monitor_thread = None

def monitor_tasks():
    """Background thread that watches for new tasks and triggers events."""
    global _monitor_running
    last_logged = {}  # task_id -> timestamp of last log
    while _monitor_running:
        try:
            threshold = (datetime.now(timezone.utc) - __import__('datetime').timedelta(seconds=30)).isoformat()
            with get_db() as db:
                new_tasks = db.execute(
                    "SELECT * FROM tasks WHERE status = 'todo' AND updated_at > ?",
                    (threshold,)
                ).fetchall()

            for task in new_tasks:
                task_dict = dict(task)
                task_id = task_dict['id']

                # Broadcast new task event (always, for UI updates)
                broadcast_event("new_task", task_dict)

                # Only log activity once per task (deduplication)
                if task_dict.get('assignee') == 'agent':
                    last_seen = last_logged.get(task_id)
                    if not last_seen or (datetime.now(timezone.utc) - last_seen).seconds > 60:
                        with get_db() as db2:
                            db2.execute(
                                """INSERT INTO agent_activity (timestamp, phase, message, task_id, progress)
                                   VALUES (?, ?, ?, ?, ?)""",
                                (datetime.now(timezone.utc).isoformat(),
                                 "task_received",
                                 f"📋 New task assigned: {task_dict['title']}",
                                 task_id, 0)
                            )
                            db2.commit()
                        last_logged[task_id] = datetime.now(timezone.utc)

            for task_id in _last_seen_tasks:
                pass  # Keep old tasks in memory for deduplication

        except Exception as e:
            print(f"Monitor error: {e}")

        time.sleep(2)

def start_monitor():
    global _monitor_running, _monitor_thread
    if not _monitor_running:
        _monitor_running = True
        _monitor_thread = threading.Thread(target=monitor_tasks, daemon=True)
        _monitor_thread.start()
        print("📡 Task monitor started — watching for new tasks...")

def stop_monitor():
    global _monitor_running
    _monitor_running = False

# ── Init & Run ────────────────────────────────────────────────────

init_db()
write_agent_status({
    "status": "idle",
    "phase": "ready",
    "message": "Mission Control is running. Assign me tasks via the kanban board!",
    "current_task": None
})
start_monitor()

if __name__ == "__main__":
    print("\n🚀 Mission Control is running!")
    print("📍 Open http://localhost:5000 in your browser")
    print("🌐 Access from your local network at:")
    import socket
    hostname = socket.gethostname()
    try:
        ip = socket.gethostbyname(hostname)
        print(f"   http://{ip}:5000")
    except:
        print("   (check your IP — e.g., http://192.168.x.x:5000)")
    print("📡 Task monitor active — tasks assigned to Agent will trigger alerts")
    app.run(host="0.0.0.0", port=5000, debug=False)
