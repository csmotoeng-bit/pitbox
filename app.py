from flask import Flask, render_template, request, redirect, url_for, send_file
import sqlite3
from datetime import datetime
from pathlib import Path

app = Flask(__name__)
BASE_DIR = Path(__file__).resolve().parent
DB_NAME = BASE_DIR / "pitbox.db"


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def get_db():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            venue TEXT,
            event_date TEXT,
            notes TEXT,
            created_at TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS riders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            number TEXT,
            class_name TEXT,
            notes TEXT,
            created_at TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS vehicles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            make_model TEXT,
            race_number TEXT,
            class_name TEXT,
            notes TEXT,
            created_at TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id INTEGER,
            rider_id INTEGER,
            vehicle_id INTEGER,
            session_type TEXT NOT NULL,
            status TEXT DEFAULT 'Active',
            ended_at TEXT,
            created_at TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS timeline (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id INTEGER NOT NULL,
            entry_type TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id INTEGER NOT NULL,
            finishing_position TEXT,
            best_lap TEXT,
            status TEXT,
            created_at TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS custom_options (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            option_type TEXT NOT NULL,
            label TEXT NOT NULL,
            sort_order INTEGER DEFAULT 0
        )
    """)

    default_settings = {
        "team_name": "by LapOne",
        "device_name": "PitBox",
        "accent_colour": "#7C3AED"
    }

    for key, value in default_settings.items():
        cur.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (key, value))

    default_options = {
        "session_type": ["Practice", "Qualifying", "Heat 1", "Heat 2", "Semi Final", "Final", "Test"],
        "result_status": ["Finished", "DNF", "DNS", "Mechanical Issue", "Crash"],
        "note_category": ["Rider Comment", "Mechanic Note", "Track Condition", "Issue", "General"],
        "setup_category": ["Tyres", "Suspension", "Gearing", "Fuel", "Other"],
        "debrief_category": ["Entry Grip", "Mid-Corner", "Exit Traction", "Braking", "Confidence"],
        "quick_log": [
            "Grip Issue",
            "Wheelspin",
            "Track Watered",
            "Good Start",
            "Poor Start",
            "Crash",
            "Mechanical Issue",
            "Setup Improved",
            "Setup Worse",
            "General Note"
        ]
    }

    for option_type, labels in default_options.items():
        for index, label in enumerate(labels):
            cur.execute("""
                INSERT INTO custom_options (option_type, label, sort_order)
                SELECT ?, ?, ?
                WHERE NOT EXISTS (
                    SELECT 1 FROM custom_options WHERE option_type = ? AND label = ?
                )
            """, (option_type, label, index, option_type, label))

    conn.commit()
    conn.close()


def get_settings():
    conn = get_db()
    rows = conn.execute("SELECT key, value FROM settings").fetchall()
    conn.close()
    return {row["key"]: row["value"] for row in rows}


def get_options(option_type):
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM custom_options WHERE option_type = ? ORDER BY sort_order ASC, label ASC",
        (option_type,)
    ).fetchall()
    conn.close()
    return rows


def add_timeline_entry(session_id, entry_type, content):
    conn = get_db()
    conn.execute(
        "INSERT INTO timeline (session_id, entry_type, content, created_at) VALUES (?, ?, ?, ?)",
        (session_id, entry_type, content, now())
    )
    conn.commit()
    conn.close()


def get_session(session_id):
    conn = get_db()
    session = conn.execute("""
        SELECT 
            sessions.*,
            events.name AS event_name,
            events.venue AS event_venue,
            riders.name AS rider_name,
            riders.number AS rider_number,
            vehicles.name AS vehicle_name,
            vehicles.make_model AS vehicle_make_model
        FROM sessions
        LEFT JOIN events ON sessions.event_id = events.id
        LEFT JOIN riders ON sessions.rider_id = riders.id
        LEFT JOIN vehicles ON sessions.vehicle_id = vehicles.id
        WHERE sessions.id = ?
    """, (session_id,)).fetchone()
    conn.close()
    return session


def get_active_session():
    conn = get_db()
    session = conn.execute("""
        SELECT 
            sessions.*,
            events.name AS event_name,
            riders.name AS rider_name,
            vehicles.name AS vehicle_name
        FROM sessions
        LEFT JOIN events ON sessions.event_id = events.id
        LEFT JOIN riders ON sessions.rider_id = riders.id
        LEFT JOIN vehicles ON sessions.vehicle_id = vehicles.id
        WHERE sessions.status = 'Active'
        ORDER BY sessions.created_at DESC
        LIMIT 1
    """).fetchone()
    conn.close()
    return session


@app.route("/")
def dashboard():
    conn = get_db()

    sessions = conn.execute("""
        SELECT 
            sessions.*,
            events.name AS event_name,
            riders.name AS rider_name,
            vehicles.name AS vehicle_name,
            results.finishing_position AS finishing_position
        FROM sessions
        LEFT JOIN events ON sessions.event_id = events.id
        LEFT JOIN riders ON sessions.rider_id = riders.id
        LEFT JOIN vehicles ON sessions.vehicle_id = vehicles.id
        LEFT JOIN results ON results.session_id = sessions.id
        ORDER BY sessions.created_at DESC
        LIMIT 8
    """).fetchall()

    counts = {
        "events": conn.execute("SELECT COUNT(*) AS c FROM events").fetchone()["c"],
        "riders": conn.execute("SELECT COUNT(*) AS c FROM riders").fetchone()["c"],
        "vehicles": conn.execute("SELECT COUNT(*) AS c FROM vehicles").fetchone()["c"],
        "sessions": conn.execute("SELECT COUNT(*) AS c FROM sessions").fetchone()["c"],
    }

    conn.close()

    return render_template(
        "dashboard.html",
        sessions=sessions,
        counts=counts,
        active_session=get_active_session(),
        quick_logs=get_options("quick_log"),
        settings=get_settings()
    )


@app.route("/backup")
def backup_database():
    return send_file(DB_NAME, as_attachment=True, download_name=f"pitbox_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db")


@app.route("/quick_log", methods=["POST"])
def dashboard_quick_log():
    active_session = get_active_session()

    if active_session:
        add_timeline_entry(active_session["id"], "Quick Log", request.form["label"])

    return redirect(url_for("dashboard"))


@app.route("/events")
def events():
    conn = get_db()
    rows = conn.execute("SELECT * FROM events ORDER BY event_date DESC, created_at DESC").fetchall()
    conn.close()
    return render_template("list.html", title="Events", item_type="event", items=rows, settings=get_settings())


@app.route("/riders")
def riders():
    conn = get_db()
    rows = conn.execute("SELECT * FROM riders ORDER BY name ASC").fetchall()
    conn.close()
    return render_template("list.html", title="Riders", item_type="rider", items=rows, settings=get_settings())


@app.route("/vehicles")
def vehicles():
    conn = get_db()
    rows = conn.execute("SELECT * FROM vehicles ORDER BY name ASC").fetchall()
    conn.close()
    return render_template("list.html", title="Vehicles", item_type="vehicle", items=rows, settings=get_settings())


@app.route("/events/new", methods=["GET", "POST"])
def new_event():
    if request.method == "POST":
        conn = get_db()
        conn.execute(
            "INSERT INTO events (name, venue, event_date, notes, created_at) VALUES (?, ?, ?, ?, ?)",
            (request.form["name"], request.form["venue"], request.form["event_date"], request.form["notes"], now())
        )
        conn.commit()
        conn.close()
        return redirect(url_for("events"))

    return render_template("form.html", title="New Event", form_type="event", settings=get_settings())


@app.route("/riders/new", methods=["GET", "POST"])
def new_rider():
    if request.method == "POST":
        conn = get_db()
        conn.execute(
            "INSERT INTO riders (name, number, class_name, notes, created_at) VALUES (?, ?, ?, ?, ?)",
            (request.form["name"], request.form["number"], request.form["class_name"], request.form["notes"], now())
        )
        conn.commit()
        conn.close()
        return redirect(url_for("riders"))

    return render_template("form.html", title="New Rider", form_type="rider", settings=get_settings())


@app.route("/vehicles/new", methods=["GET", "POST"])
def new_vehicle():
    if request.method == "POST":
        conn = get_db()
        conn.execute(
            "INSERT INTO vehicles (name, make_model, race_number, class_name, notes, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                request.form["name"],
                request.form["make_model"],
                request.form["race_number"],
                request.form["class_name"],
                request.form["notes"],
                now()
            )
        )
        conn.commit()
        conn.close()
        return redirect(url_for("vehicles"))

    return render_template("form.html", title="New Vehicle", form_type="vehicle", settings=get_settings())


@app.route("/events/<int:item_id>")
def event_detail(item_id):
    conn = get_db()
    item = conn.execute("SELECT * FROM events WHERE id = ?", (item_id,)).fetchone()
    sessions = conn.execute("""
        SELECT sessions.*, riders.name AS rider_name, vehicles.name AS vehicle_name, results.finishing_position
        FROM sessions
        LEFT JOIN riders ON sessions.rider_id = riders.id
        LEFT JOIN vehicles ON sessions.vehicle_id = vehicles.id
        LEFT JOIN results ON results.session_id = sessions.id
        WHERE sessions.event_id = ?
        ORDER BY sessions.created_at DESC
    """, (item_id,)).fetchall()
    conn.close()
    return render_template("detail.html", title=item["name"], item=item, item_type="event", sessions=sessions, settings=get_settings())


@app.route("/riders/<int:item_id>")
def rider_detail(item_id):
    conn = get_db()
    item = conn.execute("SELECT * FROM riders WHERE id = ?", (item_id,)).fetchone()
    sessions = conn.execute("""
        SELECT sessions.*, events.name AS event_name, vehicles.name AS vehicle_name, results.finishing_position
        FROM sessions
        LEFT JOIN events ON sessions.event_id = events.id
        LEFT JOIN vehicles ON sessions.vehicle_id = vehicles.id
        LEFT JOIN results ON results.session_id = sessions.id
        WHERE sessions.rider_id = ?
        ORDER BY sessions.created_at DESC
    """, (item_id,)).fetchall()
    conn.close()
    return render_template("detail.html", title=item["name"], item=item, item_type="rider", sessions=sessions, settings=get_settings())


@app.route("/vehicles/<int:item_id>")
def vehicle_detail(item_id):
    conn = get_db()
    item = conn.execute("SELECT * FROM vehicles WHERE id = ?", (item_id,)).fetchone()
    sessions = conn.execute("""
        SELECT sessions.*, events.name AS event_name, riders.name AS rider_name, results.finishing_position
        FROM sessions
        LEFT JOIN events ON sessions.event_id = events.id
        LEFT JOIN riders ON sessions.rider_id = riders.id
        LEFT JOIN results ON results.session_id = sessions.id
        WHERE sessions.vehicle_id = ?
        ORDER BY sessions.created_at DESC
    """, (item_id,)).fetchall()
    conn.close()
    return render_template("detail.html", title=item["name"], item=item, item_type="vehicle", sessions=sessions, settings=get_settings())


@app.route("/delete/<item_type>/<int:item_id>", methods=["POST"])
def delete_item(item_type, item_id):
    conn = get_db()

    if item_type == "event":
        conn.execute("DELETE FROM sessions WHERE event_id = ?", (item_id,))
        conn.execute("DELETE FROM events WHERE id = ?", (item_id,))
        redirect_target = "events"

    elif item_type == "rider":
        conn.execute("DELETE FROM sessions WHERE rider_id = ?", (item_id,))
        conn.execute("DELETE FROM riders WHERE id = ?", (item_id,))
        redirect_target = "riders"

    elif item_type == "vehicle":
        conn.execute("DELETE FROM sessions WHERE vehicle_id = ?", (item_id,))
        conn.execute("DELETE FROM vehicles WHERE id = ?", (item_id,))
        redirect_target = "vehicles"

    else:
        conn.close()
        return redirect(url_for("dashboard"))

    conn.commit()
    conn.close()
    return redirect(url_for(redirect_target))


@app.route("/sessions")
def sessions():
    conn = get_db()
    rows = conn.execute("""
        SELECT 
            sessions.*,
            events.name AS event_name,
            riders.name AS rider_name,
            vehicles.name AS vehicle_name,
            results.finishing_position
        FROM sessions
        LEFT JOIN events ON sessions.event_id = events.id
        LEFT JOIN riders ON sessions.rider_id = riders.id
        LEFT JOIN vehicles ON sessions.vehicle_id = vehicles.id
        LEFT JOIN results ON results.session_id = sessions.id
        ORDER BY sessions.created_at DESC
    """).fetchall()
    conn.close()
    return render_template("list.html", title="Sessions", item_type="session", items=rows, settings=get_settings())


@app.route("/sessions/new", methods=["GET", "POST"])
def new_session():
    conn = get_db()

    if request.method == "POST":
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO sessions (event_id, rider_id, vehicle_id, session_type, status, created_at)
            VALUES (?, ?, ?, ?, 'Active', ?)
        """, (
            request.form["event_id"],
            request.form["rider_id"],
            request.form["vehicle_id"],
            request.form["session_type"],
            now()
        ))
        session_id = cur.lastrowid
        conn.commit()
        conn.close()

        add_timeline_entry(session_id, "Session Started", f"{request.form['session_type']} started.")
        return redirect(url_for("session_detail", session_id=session_id))

    events_data = conn.execute("SELECT * FROM events ORDER BY event_date DESC, created_at DESC").fetchall()
    riders_data = conn.execute("SELECT * FROM riders ORDER BY name ASC").fetchall()
    vehicles_data = conn.execute("SELECT * FROM vehicles ORDER BY name ASC").fetchall()
    conn.close()

    return render_template(
        "new_session.html",
        events=events_data,
        riders=riders_data,
        vehicles=vehicles_data,
        session_types=get_options("session_type"),
        settings=get_settings()
    )


@app.route("/sessions/<int:session_id>")
def session_detail(session_id):
    session = get_session(session_id)

    conn = get_db()
    timeline = conn.execute(
        "SELECT * FROM timeline WHERE session_id = ? ORDER BY created_at ASC",
        (session_id,)
    ).fetchall()
    result = conn.execute(
        "SELECT * FROM results WHERE session_id = ? ORDER BY created_at DESC LIMIT 1",
        (session_id,)
    ).fetchone()
    conn.close()

    return render_template(
        "session_detail.html",
        session=session,
        timeline=timeline,
        result=result,
        result_statuses=get_options("result_status"),
        note_categories=get_options("note_category"),
        setup_categories=get_options("setup_category"),
        debrief_categories=get_options("debrief_category"),
        quick_logs=get_options("quick_log"),
        settings=get_settings()
    )


@app.route("/sessions/<int:session_id>/quick_log", methods=["POST"])
def session_quick_log(session_id):
    add_timeline_entry(session_id, "Quick Log", request.form["label"])
    return redirect(url_for("session_detail", session_id=session_id))


@app.route("/sessions/<int:session_id>/end", methods=["POST"])
def end_session(session_id):
    conn = get_db()
    conn.execute(
        "UPDATE sessions SET status = 'Ended', ended_at = ? WHERE id = ?",
        (now(), session_id)
    )
    conn.commit()
    conn.close()

    add_timeline_entry(session_id, "Session Ended", "Session was ended.")
    return redirect(url_for("session_detail", session_id=session_id))


@app.route("/sessions/<int:session_id>/delete", methods=["POST"])
def delete_session(session_id):
    conn = get_db()
    conn.execute("DELETE FROM timeline WHERE session_id = ?", (session_id,))
    conn.execute("DELETE FROM results WHERE session_id = ?", (session_id,))
    conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
    conn.commit()
    conn.close()
    return redirect(url_for("sessions"))


@app.route("/timeline/<int:entry_id>/delete", methods=["POST"])
def delete_timeline_entry(entry_id):
    conn = get_db()
    entry = conn.execute("SELECT session_id FROM timeline WHERE id = ?", (entry_id,)).fetchone()

    if entry:
        session_id = entry["session_id"]
        conn.execute("DELETE FROM timeline WHERE id = ?", (entry_id,))
        conn.commit()
        conn.close()
        return redirect(url_for("session_detail", session_id=session_id))

    conn.close()
    return redirect(url_for("dashboard"))


@app.route("/sessions/<int:session_id>/add_note", methods=["POST"])
def add_note(session_id):
    add_timeline_entry(session_id, f"Note - {request.form['category']}", request.form["content"])
    return redirect(url_for("session_detail", session_id=session_id))


@app.route("/sessions/<int:session_id>/add_setup", methods=["POST"])
def add_setup(session_id):
    add_timeline_entry(session_id, f"Setup Change - {request.form['category']}", request.form["content"])
    return redirect(url_for("session_detail", session_id=session_id))


@app.route("/sessions/<int:session_id>/add_debrief", methods=["POST"])
def add_debrief(session_id):
    add_timeline_entry(session_id, f"Rider Debrief - {request.form['category']}", request.form["content"])
    return redirect(url_for("session_detail", session_id=session_id))


@app.route("/sessions/<int:session_id>/add_result", methods=["POST"])
def add_result(session_id):
    conn = get_db()
    conn.execute("""
        INSERT INTO results (session_id, finishing_position, best_lap, status, created_at)
        VALUES (?, ?, ?, ?, ?)
    """, (
        session_id,
        request.form["finishing_position"],
        request.form["best_lap"],
        request.form["status"],
        now()
    ))
    conn.commit()
    conn.close()

    add_timeline_entry(
        session_id,
        "Result",
        f"Finished {request.form['finishing_position']}. Best lap: {request.form['best_lap']}. Status: {request.form['status']}."
    )

    return redirect(url_for("session_detail", session_id=session_id))


@app.route("/sessions/<int:session_id>/story")
def story(session_id):
    session = get_session(session_id)

    conn = get_db()
    timeline = conn.execute("SELECT * FROM timeline WHERE session_id = ? ORDER BY created_at ASC", (session_id,)).fetchall()
    result = conn.execute("SELECT * FROM results WHERE session_id = ? ORDER BY created_at DESC LIMIT 1", (session_id,)).fetchone()
    conn.close()

    story_text = generate_story(session, timeline, result)

    return render_template(
        "story.html",
        session=session,
        timeline=timeline,
        result=result,
        story_text=story_text,
        settings=get_settings()
    )


@app.route("/sessions/<int:session_id>/report")
def session_report(session_id):
    session = get_session(session_id)

    conn = get_db()
    timeline = conn.execute(
        "SELECT * FROM timeline WHERE session_id = ? ORDER BY created_at ASC",
        (session_id,)
    ).fetchall()

    result = conn.execute(
        "SELECT * FROM results WHERE session_id = ? ORDER BY created_at DESC LIMIT 1",
        (session_id,)
    ).fetchone()
    conn.close()

    quick_logs = [e for e in timeline if e["entry_type"] == "Quick Log"]
    notes = [e for e in timeline if e["entry_type"].startswith("Note")]
    setup_changes = [e for e in timeline if e["entry_type"].startswith("Setup Change")]
    debriefs = [e for e in timeline if e["entry_type"].startswith("Rider Debrief")]

    story_text = generate_story(session, timeline, result)

    return render_template(
        "session_report.html",
        session=session,
        timeline=timeline,
        result=result,
        quick_logs=quick_logs,
        notes=notes,
        setup_changes=setup_changes,
        debriefs=debriefs,
        story_text=story_text,
        settings=get_settings()
    )


def generate_story(session, timeline, result):
    lines = [
        f"{session['rider_name']} completed {session['session_type']} at {session['event_name']}."
    ]

    quick_logs = [e for e in timeline if e["entry_type"] == "Quick Log"]
    notes = [e for e in timeline if e["entry_type"].startswith("Note")]
    setup_changes = [e for e in timeline if e["entry_type"].startswith("Setup Change")]
    debriefs = [e for e in timeline if e["entry_type"].startswith("Rider Debrief")]

    if quick_logs:
        lines.append(f"{len(quick_logs)} quick trackside event(s) were logged.")

    if notes:
        lines.append(f"The team recorded {len(notes)} note(s).")

    if setup_changes:
        lines.append(f"{len(setup_changes)} setup change(s) were logged.")

    if debriefs:
        lines.append("Rider feedback was captured to support future performance improvements.")

    if result:
        lines.append(
            f"The final recorded result was {result['finishing_position']} with status '{result['status']}'."
        )

    lines.append("This session record can be used to review what happened and help the rider improve.")

    return " ".join(lines)


@app.route("/settings")
def settings():
    option_types = {
        "session_type": "Session Types",
        "result_status": "Result Statuses",
        "note_category": "Note Categories",
        "setup_category": "Setup Categories",
        "debrief_category": "Debrief Categories",
        "quick_log": "Quick Log Buttons"
    }

    options = {key: get_options(key) for key in option_types}

    return render_template(
        "settings.html",
        settings=get_settings(),
        option_types=option_types,
        options=options
    )


@app.route("/settings/update", methods=["POST"])
def update_settings():
    conn = get_db()
    conn.execute("UPDATE settings SET value = ? WHERE key = ?", (request.form["team_name"], "team_name"))
    conn.execute("UPDATE settings SET value = ? WHERE key = ?", (request.form["device_name"], "device_name"))
    conn.execute("UPDATE settings SET value = ? WHERE key = ?", (request.form["accent_colour"], "accent_colour"))
    conn.commit()
    conn.close()
    return redirect(url_for("settings"))


@app.route("/settings/options/add", methods=["POST"])
def add_custom_option():
    conn = get_db()
    conn.execute(
        "INSERT INTO custom_options (option_type, label, sort_order) VALUES (?, ?, 999)",
        (request.form["option_type"], request.form["label"])
    )
    conn.commit()
    conn.close()
    return redirect(url_for("settings"))


@app.route("/settings/options/<int:option_id>/delete", methods=["POST"])
def delete_custom_option(option_id):
    conn = get_db()
    conn.execute("DELETE FROM custom_options WHERE id = ?", (option_id,))
    conn.commit()
    conn.close()
    return redirect(url_for("settings"))


if __name__ == "__main__":
    init_db()
    app.run(debug=True, host="127.0.0.1", port=5000)