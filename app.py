"""
StudySerenity - a student wellbeing companion.

Stack: Flask (backend) + SQLite via Python's built-in sqlite3 + Bootstrap (frontend).
Everything lives in this one file so it is easy to read top to bottom:

    1. Setup and configuration
    2. Database (tables, seed data, helper functions)
    3. Login helpers
    4. Pages: home, register / login / logout
    5. Pages: dashboard, mood tracker (create, read, update, delete)
    6. Pages: recommendations, stress check, relax, helplines
    7. Pages: admin panel
"""
import os
import random
import re
import sqlite3
from datetime import date, datetime, timedelta
from functools import wraps

from flask import (Flask, abort, flash, g, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

# ---------------------------------------------------------------------------
# 1. Setup and configuration
# ---------------------------------------------------------------------------
BASE_DIR = os.path.abspath(os.path.dirname(__file__))

app = Flask(__name__)
# The secret key signs the login cookie. Change it before any real deployment.
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-only-change-me")
app.config["DATABASE"] = os.environ.get(
    "STUDYSERENITY_DB", os.path.join(BASE_DIR, "studyserenity.db"))

MOOD_LABELS = {1: "Very low", 2: "Low", 3: "Okay", 4: "Good", 5: "Great"}

REC_TYPES = {
    "music": "Music",
    "breathing": "Breathing",
    "grounding": "Grounding",
    "task": "Small task",
    "doodle": "Doodle",
    "journal": "Journal",
    "study": "Study reset",
    "sleep": "Sleep",
}

# Perceived Stress Scale, 4-item short form. The bool says "reverse scored".
STRESS_QUESTIONS = [
    ("In the last month, how often have you felt that you were unable to "
     "control the important things in your life?", False),
    ("In the last month, how often have you felt confident about your ability "
     "to handle your personal problems?", True),
    ("In the last month, how often have you felt that things were going "
     "your way?", True),
    ("In the last month, how often have you felt that difficulties were "
     "piling up so high that you could not overcome them?", False),
]
STRESS_OPTIONS = ["Never", "Almost never", "Sometimes", "Fairly often",
                  "Very often"]

# ---------------------------------------------------------------------------
# 2. Database
# ---------------------------------------------------------------------------
SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    is_admin      INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mood_entries (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    entry_date  TEXT NOT NULL,
    mood_score  INTEGER NOT NULL CHECK (mood_score BETWEEN 1 AND 5),
    sleep_hours REAL,
    note        TEXT
);
CREATE TABLE IF NOT EXISTS stress_checks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    entry_date  TEXT NOT NULL,
    total_score INTEGER NOT NULL,
    level       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS recommendations (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    type        TEXT NOT NULL,
    description TEXT NOT NULL,
    link        TEXT,
    mood_min    INTEGER NOT NULL,
    mood_max    INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS user_feedback (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id           INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    recommendation_id INTEGER NOT NULL REFERENCES recommendations(id) ON DELETE CASCADE,
    helpful           INTEGER NOT NULL,
    created_at        TEXT NOT NULL,
    UNIQUE (user_id, recommendation_id)
);
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS helplines (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    phone       TEXT NOT NULL,
    city        TEXT NOT NULL,
    language    TEXT NOT NULL,
    category    TEXT NOT NULL,
    verified_on TEXT
);
"""


# (title, type, description, link, mood_min, mood_max)
SEED_RECOMMENDATIONS = [
    # Breathing
    ("Box breathing", "breathing",
     "Breathe in for 4, hold for 4, breathe out for 4, hold for 4. "
     "Repeat four rounds. The Relax page has a guide you can follow.",
     "/relax", 1, 5),
    ("4-7-8 breathing", "breathing",
     "Breathe in through your nose for 4, hold for 7, breathe out slowly "
     "through your mouth for 8. Do three rounds.", "/relax", 1, 4),
    ("Two minutes of belly breathing", "breathing",
     "Place a hand on your stomach and breathe so that the hand rises. "
     "Make each breath out a little longer than the breath in.",
     "/relax", 1, 5),
    # Grounding
    ("5-4-3-2-1 grounding", "grounding",
     "Name 5 things you can see, 4 you can touch, 3 you can hear, "
     "2 you can smell and 1 you can taste. It brings attention back to now.",
     "/relax", 1, 2),
    ("Quick body scan", "grounding",
     "Starting at your feet and moving up, notice each part of your body "
     "for a few seconds. Relax any part that feels tight.", "/relax", 1, 3),
    # Small tasks
    ("Water and a two-minute stretch", "task",
     "Drink a glass of water and stretch your neck, shoulders and back. "
     "Small body care helps the mind too.", "", 1, 3),
    ("Step outside for ten minutes", "task",
     "Walk without your phone if you can. Fresh air and daylight help "
     "reset a heavy day.", "", 1, 3),
    ("Message someone you trust", "task",
     "Send a friend or family member a short message. You do not need to "
     "explain everything, just say hello.", "", 1, 3),
    ("Tidy one small corner", "task",
     "Clear just your desk or one shelf. A small finished job can lift "
     "the mood.", "", 2, 3),
    ("Write tomorrow's top three tasks", "task",
     "Three lines on paper. It stops the mind from carrying the list "
     "around.", "", 3, 4),
    ("Celebrate one small win", "task",
     "Note one thing you finished this week, however small.",
     "", 4, 5),
    ("Send someone a kind message", "task",
     "Thank a friend or teacher. Good moods are worth sharing.", "", 4, 5),
    # Doodle
    ("Draw your mood as weather", "doodle",
     "Sunny, foggy, stormy? Sketch it in two minutes. No skill needed.",
     "", 1, 3),
    ("Fill a page with one pattern", "doodle",
     "Repeat a simple shape such as waves, circles or triangles until the "
     "page is full.", "", 1, 4),
    ("Sketch your happy place", "doodle",
     "Draw a place where you feel at ease, real or imagined. Add small "
     "details.", "", 3, 5),
    # Journal
    ("Three-line journal", "journal",
     "Write: what is weighing on me, what is in my control, one small "
     "step I can take today.", "", 1, 2),
    ("Brain dump", "journal",
     "Set a five-minute timer and write every thought without editing. "
     "Close the page when the timer ends.", "", 2, 3),
    ("Gratitude list", "journal",
     "Write three things, big or small, that went well today.",
     "", 3, 5),
    # Study resets
    ("Start with ten minutes", "study",
     "Pick the smallest part of your task and work on it for just ten "
     "minutes. Starting is the hard part.", "", 1, 3),
    ("Pomodoro cycle", "study",
     "Study for 25 minutes, rest for 5. After four rounds take a longer "
     "break of 15 to 20 minutes.", "", 2, 4),
    ("Five-minute reset before studying", "study",
     "Stretch, drink water, clear your desk, then begin. A clean start "
     "makes focus easier.", "", 3, 4),
    # Sleep (only suggested when sleep is under 6 hours)
    ("Wind-down routine tonight", "sleep",
     "Put screens away 30 minutes before bed, dim the lights and keep "
     "your wake-up time the same tomorrow.", "", 1, 5),
    ("Warm drink and a book", "sleep",
     "A warm, caffeine-free drink and a few pages of an easy book can "
     "help your body slow down.", "", 1, 5),
    ("Park tomorrow's worries on paper", "sleep",
     "Write down whatever is on your mind before bed, then tell yourself "
     "you will deal with it tomorrow.", "", 1, 5),
]

# Music: the creator's own public Spotify playlists. They show as an embedded
# player. Mood ranges: 1 = very low ... 5 = great.
PLAYLIST_RECOMMENDATIONS = [
    ("Just Move", "music",
     "Bollywood dance songs. Stand up, play one track and move however you "
     "like. A few minutes of movement can lift a flat mood.",
     "https://open.spotify.com/playlist/7uQG9XEXBODaHugiHrCw0g", 2, 5),
    ("The Whole Point", "music",
     "A playlist full of life. Press play and let it keep you company during "
     "a study session or a break.",
     "https://open.spotify.com/playlist/0RJfgXMkR6ypQVtbBUX2M6", 2, 5),
    ("Rhythm & Beats", "music",
     "English songs with a steady beat. Good for settling into a task or "
     "getting started when motivation is low.",
     "https://open.spotify.com/playlist/20LjYwDmRTEhVbhvX5Btit", 3, 5),
]


def spotify_search(query):
    """Link to a Spotify search page (no API key and no playlist ID needed)."""
    return "https://open.spotify.com/search/" + query.replace(" ", "%20")


# More music for calm, focus and good days. These open Spotify search results.
EXTRA_MUSIC = [
    ("Peaceful piano", "music",
     "Slow, gentle solo piano with no words to follow. Composers such as "
     "Ludovico Einaudi and Max Richter are a good place to start.",
     spotify_search("Peaceful Piano"), 1, 3),
    ("Ambient calm", "music",
     "Soft, drifting sound with no sharp beats, for example Brian Eno's "
     "ambient albums. Let it run quietly while you rest.",
     spotify_search("Brian Eno ambient"), 1, 3),
    ("Soft voice, slow songs", "music",
     "Quiet, warm vocals such as Norah Jones. Easy company when you want "
     "music but not noise.", spotify_search("Norah Jones"), 1, 3),
    ("Lo-fi beats for focus", "music",
     "Steady, wordless lo-fi to help you sit down and start studying.",
     spotify_search("lofi beats"), 2, 4),
    ("Jazz to study by", "music",
     "Relaxed instrumental jazz that stays in the background. Spotify's "
     "Jazz Relax playlist is a good start.",
     spotify_search("Jazz Relax"), 3, 4),
    ("Sunny acoustic", "music",
     "Easygoing acoustic songs such as Jack Johnson for a good day.",
     spotify_search("Jack Johnson"), 4, 5),
]

# (name, phone, city, language, category, verified_on)
SEED_HELPLINES = [
    ("Tele-MANAS (national mental health helpline)",
     "14416 or 1800-891-4416", "All India",
     "About 20 languages", "National helpline", "2026-11-21"),
    ("KIRAN mental health rehabilitation helpline",
     "1800-599-0019", "All India",
     "13 languages", "National helpline", "2026-11-21"),
    ("Emergency services (police, ambulance, fire)",
     "112", "All India", "Hindi, English and others", "Emergency", None),
]


def get_db():
    """Open one database connection per request and reuse it."""
    if "db" not in g:
        g.db = sqlite3.connect(app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row      # rows behave like dictionaries
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_error):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def apply_music_upgrade(db):
    """
    One-time upgrade of the music suggestions (remembered in the meta table,
    so a restart never undoes what an admin removes later):
      * remove the old artist-search items,
      * replace any saved copy of the personal playlists (even one with a
        "?si=..." share link) with the clean version,
      * make sure the extra picks exist.
    Users, mood entries and feedback are not touched.
    """
    if db.execute("SELECT 1 FROM meta WHERE key = 'music_v2'").fetchone():
        return
    db.execute("DELETE FROM recommendations WHERE type = 'music' "
               "AND link LIKE 'https://open.spotify.com/search/%'")
    for rec in PLAYLIST_RECOMMENDATIONS:
        # Also catches copies saved with a tracking part such as "?si=abc".
        db.execute("DELETE FROM recommendations WHERE link LIKE ?",
                   (rec[3] + "%",))
    for rec in PLAYLIST_RECOMMENDATIONS + EXTRA_MUSIC:
        if not db.execute("SELECT 1 FROM recommendations WHERE link = ?",
                          (rec[3],)).fetchone():
            db.execute(
                "INSERT INTO recommendations "
                "(title, type, description, link, mood_min, mood_max) "
                "VALUES (?, ?, ?, ?, ?, ?)", rec)
    db.execute("INSERT INTO meta (key, value) VALUES ('music_v2', '1')")


def init_db():
    """Create tables if needed and fill the content tables on first run."""
    db = sqlite3.connect(app.config["DATABASE"])
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(SCHEMA)
    fresh = db.execute(
        "SELECT COUNT(*) FROM recommendations").fetchone()[0] == 0
    if fresh:
        db.executemany(
            "INSERT INTO recommendations "
            "(title, type, description, link, mood_min, mood_max) "
            "VALUES (?, ?, ?, ?, ?, ?)", SEED_RECOMMENDATIONS)
    apply_music_upgrade(db)
    if db.execute("SELECT COUNT(*) FROM helplines").fetchone()[0] == 0:
        db.executemany(
            "INSERT INTO helplines "
            "(name, phone, city, language, category, verified_on) "
            "VALUES (?, ?, ?, ?, ?, ?)", SEED_HELPLINES)
    db.commit()
    db.close()


init_db()

# ---------------------------------------------------------------------------
# 3. Login helpers
# ---------------------------------------------------------------------------


@app.before_request
def load_logged_in_user():
    """Runs before every request: put the logged-in user (or None) in g.user."""
    user_id = session.get("user_id")
    g.user = None
    if user_id is not None:
        g.user = get_db().execute(
            "SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if g.user is None:          # account no longer exists
            session.clear()


@app.context_processor
def inject_template_globals():
    return {"mood_labels": MOOD_LABELS, "rec_types": REC_TYPES,
            "today": date.today().isoformat()}


SPOTIFY_LINK = re.compile(
    r"^https://open\.spotify\.com/(playlist|album|track|episode|show)/"
    r"([A-Za-z0-9]+)")


@app.template_filter("spotify_embed")
def spotify_embed(link):
    """Turn a normal Spotify share link into the address used for the player."""
    match = SPOTIFY_LINK.match(link or "")
    if not match:
        return ""
    return "https://open.spotify.com/embed/%s/%s?utm_source=generator" % (
        match.group(1), match.group(2))


def login_required(view):
    @wraps(view)
    def wrapped(**kwargs):
        if g.user is None:
            flash("Please log in to continue.", "info")
            return redirect(url_for("login", next=request.path))
        return view(**kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(**kwargs):
        if not g.user["is_admin"]:
            abort(403)
        return view(**kwargs)
    return wrapped


def safe_next(target):
    """Only allow redirects to pages inside this site."""
    if target and target.startswith("/") and not target.startswith("//"):
        return target
    return url_for("dashboard")


def safe_link(link):
    """Accept empty, site-internal (/relax) or http(s) links only."""
    link = (link or "").strip()
    if link == "":
        return ""
    if link.startswith("/") and not link.startswith("//"):
        return link
    if link.startswith("http://") or link.startswith("https://"):
        return link
    return None

# ---------------------------------------------------------------------------
# 4. Home, register, login, logout
# ---------------------------------------------------------------------------


@app.route("/")
def home():
    if g.user:
        return redirect(url_for("dashboard"))
    return render_template("home.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        db = get_db()
        error = None
        if not name:
            error = "Please enter your name."
        elif "@" not in email or "." not in email.split("@")[-1]:
            error = "Please enter a valid email address."
        elif len(password) < 6:
            error = "Choose a password with at least 6 characters."
        elif db.execute("SELECT 1 FROM users WHERE email = ?",
                        (email,)).fetchone():
            error = "That email is already registered. Try logging in."
        if error is None:
            # The very first account becomes the admin (used for the demo).
            first_user = db.execute(
                "SELECT COUNT(*) FROM users").fetchone()[0] == 0
            db.execute(
                "INSERT INTO users (name, email, password_hash, is_admin, "
                "created_at) VALUES (?, ?, ?, ?, ?)",
                (name, email, generate_password_hash(password),
                 1 if first_user else 0, datetime.now().isoformat()))
            db.commit()
            flash("Your account is ready. Log in to begin.", "success")
            return redirect(url_for("login"))
        flash(error, "danger")
        return render_template("register.html", form=request.form)
    return render_template("register.html", form={})


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = get_db().execute(
            "SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if user is None or not check_password_hash(user["password_hash"],
                                                   password):
            flash("That email and password don't match. Try again.", "danger")
            return render_template("login.html", form=request.form)
        session.clear()
        session["user_id"] = user["id"]
        return redirect(safe_next(request.args.get("next")))
    return render_template("login.html", form={})


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You are logged out.", "info")
    return redirect(url_for("home"))

# ---------------------------------------------------------------------------
# 5. Dashboard and mood tracker
# ---------------------------------------------------------------------------


def is_low_streak(db, user_id):
    """True when the last three entries are all 'Low' or 'Very low'."""
    rows = db.execute(
        "SELECT mood_score FROM mood_entries WHERE user_id = ? "
        "ORDER BY entry_date DESC, id DESC LIMIT 3", (user_id,)).fetchall()
    return len(rows) == 3 and all(r["mood_score"] <= 2 for r in rows)


@app.route("/dashboard")
@login_required
def dashboard():
    db = get_db()
    uid = g.user["id"]
    recent = db.execute(
        "SELECT * FROM mood_entries WHERE user_id = ? "
        "ORDER BY entry_date DESC, id DESC LIMIT 14", (uid,)).fetchall()
    chart_rows = list(reversed(recent))
    chart = {
        "labels": [date.fromisoformat(r["entry_date"]).strftime("%d %b")
                   for r in chart_rows],
        "mood": [r["mood_score"] for r in chart_rows],
        "sleep": [r["sleep_hours"] for r in chart_rows],
    }
    week_start = (date.today() - timedelta(days=6)).isoformat()
    week = db.execute(
        "SELECT AVG(mood_score) AS mood, AVG(sleep_hours) AS sleep, "
        "COUNT(*) AS n FROM mood_entries "
        "WHERE user_id = ? AND entry_date >= ?", (uid, week_start)).fetchone()
    total = db.execute(
        "SELECT COUNT(*) FROM mood_entries WHERE user_id = ?",
        (uid,)).fetchone()[0]
    last_stress = db.execute(
        "SELECT * FROM stress_checks WHERE user_id = ? "
        "ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
    return render_template(
        "dashboard.html", recent=recent[:5], chart=chart, week=week,
        total=total, last_stress=last_stress,
        low_streak=is_low_streak(db, uid))


def parse_entry_form(form):
    """Check the mood form. Returns (values, error_message)."""
    try:
        mood = int(form.get("mood_score", ""))
    except ValueError:
        return None, "Please pick how you feel."
    if mood not in MOOD_LABELS:
        return None, "Please pick how you feel."
    try:
        entry_date = datetime.strptime(form.get("entry_date", ""),
                                       "%Y-%m-%d").date()
    except ValueError:
        return None, "Please choose a valid date."
    if entry_date > date.today():
        return None, "The date can't be in the future."
    sleep_raw = form.get("sleep_hours", "").strip()
    sleep = None
    if sleep_raw:
        try:
            sleep = float(sleep_raw)
        except ValueError:
            return None, "Sleep hours must be a number, like 7 or 6.5."
        if not 0 <= sleep <= 24:
            return None, "Sleep hours must be between 0 and 24."
    note = form.get("note", "").strip()[:500]
    return {"mood": mood, "date": entry_date.isoformat(),
            "sleep": sleep, "note": note}, None


@app.route("/mood/new", methods=["GET", "POST"])
@login_required
def mood_new():
    if request.method == "POST":
        values, error = parse_entry_form(request.form)
        if error:
            flash(error, "danger")
            return render_template("mood_form.html", entry=None,
                                   form=request.form,
                                   current_mood=request.form.get(
                                       "mood_score", type=int))
        db = get_db()
        cur = db.execute(
            "INSERT INTO mood_entries "
            "(user_id, entry_date, mood_score, sleep_hours, note) "
            "VALUES (?, ?, ?, ?, ?)",
            (g.user["id"], values["date"], values["mood"], values["sleep"],
             values["note"]))
        db.commit()
        flash("Mood saved. Here are some ideas for right now.", "success")
        return redirect(url_for("suggestions", entry=cur.lastrowid))
    return render_template("mood_form.html", entry=None, form={},
                           current_mood=None)


@app.route("/mood/history")
@login_required
def mood_history():
    entries = get_db().execute(
        "SELECT * FROM mood_entries WHERE user_id = ? "
        "ORDER BY entry_date DESC, id DESC", (g.user["id"],)).fetchall()
    return render_template("history.html", entries=entries)


def get_own_entry(entry_id):
    """Fetch an entry only if it belongs to the logged-in user."""
    entry = get_db().execute(
        "SELECT * FROM mood_entries WHERE id = ? AND user_id = ?",
        (entry_id, g.user["id"])).fetchone()
    if entry is None:
        abort(404)
    return entry


@app.route("/mood/<int:entry_id>/edit", methods=["GET", "POST"])
@login_required
def mood_edit(entry_id):
    entry = get_own_entry(entry_id)
    if request.method == "POST":
        values, error = parse_entry_form(request.form)
        if error:
            flash(error, "danger")
            return render_template("mood_form.html", entry=entry,
                                   form=request.form,
                                   current_mood=request.form.get(
                                       "mood_score", type=int))
        db = get_db()
        db.execute(
            "UPDATE mood_entries SET entry_date = ?, mood_score = ?, "
            "sleep_hours = ?, note = ? WHERE id = ? AND user_id = ?",
            (values["date"], values["mood"], values["sleep"], values["note"],
             entry_id, g.user["id"]))
        db.commit()
        flash("Entry updated.", "success")
        return redirect(url_for("mood_history"))
    return render_template("mood_form.html", entry=entry, form={},
                           current_mood=entry["mood_score"])


@app.route("/mood/<int:entry_id>/delete", methods=["POST"])
@login_required
def mood_delete(entry_id):
    get_own_entry(entry_id)
    db = get_db()
    db.execute("DELETE FROM mood_entries WHERE id = ? AND user_id = ?",
               (entry_id, g.user["id"]))
    db.commit()
    flash("Entry deleted.", "info")
    return redirect(url_for("mood_history"))

# ---------------------------------------------------------------------------
# 6. Recommendations, stress check, relax, helplines
# ---------------------------------------------------------------------------


def pick_recommendations(db, entry, last_stress, shuffle):
    """
    Rule-based recommender.
      1. Keep items whose mood range includes today's mood.
      2. If sleep was under 6 hours, add one wind-down idea.
      3. If the latest stress check was 'Higher', add one breathing exercise.
      4. Fill up to three ideas, one from each different type.
    A seeded random generator keeps the same picks when the page reloads;
    the 'shuffle' number changes them when the student asks for new ideas.
    """
    rng = random.Random("%s-%s" % (entry["id"], shuffle))
    rows = db.execute(
        "SELECT * FROM recommendations WHERE mood_min <= ? AND mood_max >= ? "
        "ORDER BY id", (entry["mood_score"], entry["mood_score"])).fetchall()
    by_type = {}
    for row in rows:
        by_type.setdefault(row["type"], []).append(row)

    chosen, reasons = [], []
    sleep_pool = by_type.pop("sleep", [])
    if (entry["sleep_hours"] is not None and entry["sleep_hours"] < 6
            and sleep_pool):
        chosen.append(rng.choice(sleep_pool))
        reasons.append("You slept less than 6 hours, so one idea is about "
                       "winding down tonight.")
    if last_stress is not None and last_stress["level"] == "Higher" \
            and by_type.get("breathing"):
        chosen.append(rng.choice(by_type.pop("breathing")))
        reasons.append("Your latest stress check was on the higher side, so "
                       "one idea is a breathing exercise.")
    types = sorted(by_type)
    rng.shuffle(types)
    for t in types:
        if len(chosen) >= 3:
            break
        chosen.append(rng.choice(by_type[t]))
    return chosen, reasons


@app.route("/suggestions")
@login_required
def suggestions():
    db = get_db()
    uid = g.user["id"]
    entry_id = request.args.get("entry", type=int)
    if entry_id:
        entry = get_own_entry(entry_id)
    else:
        entry = db.execute(
            "SELECT * FROM mood_entries WHERE user_id = ? "
            "ORDER BY entry_date DESC, id DESC LIMIT 1", (uid,)).fetchone()
    if entry is None:
        flash("Log your mood first and we will suggest something that fits.",
              "info")
        return redirect(url_for("mood_new"))
    shuffle = request.args.get("s", 0, type=int)
    last_stress = db.execute(
        "SELECT * FROM stress_checks WHERE user_id = ? "
        "ORDER BY id DESC LIMIT 1", (uid,)).fetchone()
    picks, reasons = pick_recommendations(db, entry, last_stress, shuffle)
    feedback = {
        r["recommendation_id"]: r["helpful"] for r in db.execute(
            "SELECT recommendation_id, helpful FROM user_feedback "
            "WHERE user_id = ?", (uid,)).fetchall()}
    return render_template(
        "suggestions.html", entry=entry, picks=picks, reasons=reasons,
        feedback=feedback, shuffle=shuffle,
        support=entry["mood_score"] == 1 or is_low_streak(db, uid))


@app.route("/feedback/<int:rec_id>", methods=["POST"])
@login_required
def feedback(rec_id):
    db = get_db()
    if db.execute("SELECT 1 FROM recommendations WHERE id = ?",
                  (rec_id,)).fetchone() is None:
        abort(404)
    helpful = 1 if request.form.get("helpful") == "1" else 0
    db.execute(
        "INSERT INTO user_feedback "
        "(user_id, recommendation_id, helpful, created_at) "
        "VALUES (?, ?, ?, ?) "
        "ON CONFLICT (user_id, recommendation_id) DO UPDATE SET "
        "helpful = excluded.helpful, created_at = excluded.created_at",
        (g.user["id"], rec_id, helpful, datetime.now().isoformat()))
    db.commit()
    return redirect(url_for("suggestions",
                            entry=request.form.get("entry", type=int),
                            s=request.form.get("s", 0, type=int)))


def stress_level(score):
    """Simple banding of the 0-16 score. Indicative only, not a diagnosis."""
    if score <= 5:
        return "Lower"
    if score <= 10:
        return "Moderate"
    return "Higher"


@app.route("/stress", methods=["GET", "POST"])
@login_required
def stress():
    if request.method == "POST":
        total = 0
        for i, (_text, reverse) in enumerate(STRESS_QUESTIONS):
            try:
                answer = int(request.form.get("q%d" % i, ""))
            except ValueError:
                answer = -1
            if answer not in range(5):
                flash("Please answer all four questions.", "danger")
                return render_template("stress.html", form=request.form,
                                       questions=STRESS_QUESTIONS,
                                       options=STRESS_OPTIONS)
            total += (4 - answer) if reverse else answer
        db = get_db()
        cur = db.execute(
            "INSERT INTO stress_checks "
            "(user_id, entry_date, total_score, level) VALUES (?, ?, ?, ?)",
            (g.user["id"], date.today().isoformat(), total,
             stress_level(total)))
        db.commit()
        return redirect(url_for("stress_result", check_id=cur.lastrowid))
    return render_template("stress.html", form={}, questions=STRESS_QUESTIONS,
                           options=STRESS_OPTIONS)


@app.route("/stress/<int:check_id>")
@login_required
def stress_result(check_id):
    db = get_db()
    check = db.execute(
        "SELECT * FROM stress_checks WHERE id = ? AND user_id = ?",
        (check_id, g.user["id"])).fetchone()
    if check is None:
        abort(404)
    history = db.execute(
        "SELECT * FROM stress_checks WHERE user_id = ? "
        "ORDER BY id DESC LIMIT 5", (g.user["id"],)).fetchall()
    return render_template("stress_result.html", check=check,
                           history=history)


@app.route("/relax")
def relax():
    return render_template("relax.html")


@app.route("/helplines")
def helplines():
    category = request.args.get("category", "").strip()
    language = request.args.get("language", "").strip()
    db = get_db()
    sql = "SELECT * FROM helplines WHERE 1 = 1"
    params = []
    if category:
        sql += " AND category = ?"
        params.append(category)
    if language:
        sql += " AND language LIKE ?"
        params.append("%" + language + "%")
    rows = db.execute(sql + " ORDER BY category, name", params).fetchall()
    categories = [r[0] for r in db.execute(
        "SELECT DISTINCT category FROM helplines ORDER BY category")]
    return render_template("helplines.html", rows=rows,
                           categories=categories, category=category,
                           language=language)

# ---------------------------------------------------------------------------
# 7. Admin panel (first registered user)
# ---------------------------------------------------------------------------


@app.route("/admin")
@admin_required
def admin():
    db = get_db()
    return render_template(
        "admin.html",
        helplines=db.execute(
            "SELECT * FROM helplines ORDER BY category, name").fetchall(),
        recs=db.execute(
            "SELECT * FROM recommendations ORDER BY type, id").fetchall(),
        counts={
            "users": db.execute("SELECT COUNT(*) FROM users").fetchone()[0],
            "entries": db.execute(
                "SELECT COUNT(*) FROM mood_entries").fetchone()[0],
            "checks": db.execute(
                "SELECT COUNT(*) FROM stress_checks").fetchone()[0],
        })


@app.route("/admin/helplines/add", methods=["POST"])
@admin_required
def admin_helpline_add():
    f = request.form
    name, phone = f.get("name", "").strip(), f.get("phone", "").strip()
    city = f.get("city", "").strip() or "All India"
    language = f.get("language", "").strip() or "Not listed"
    category = f.get("category", "").strip() or "Other"
    verified = f.get("verified_on", "").strip() or None
    if verified:
        try:
            datetime.strptime(verified, "%Y-%m-%d")
        except ValueError:
            verified = None
    if not name or not phone:
        flash("A helpline needs a name and a phone number.", "danger")
    else:
        db = get_db()
        db.execute(
            "INSERT INTO helplines "
            "(name, phone, city, language, category, verified_on) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (name, phone, city, language, category, verified))
        db.commit()
        flash("Helpline added.", "success")
    return redirect(url_for("admin"))


@app.route("/admin/helplines/<int:item_id>/delete", methods=["POST"])
@admin_required
def admin_helpline_delete(item_id):
    db = get_db()
    db.execute("DELETE FROM helplines WHERE id = ?", (item_id,))
    db.commit()
    flash("Helpline removed.", "info")
    return redirect(url_for("admin"))


@app.route("/admin/recommendations/add", methods=["POST"])
@admin_required
def admin_rec_add():
    f = request.form
    title = f.get("title", "").strip()
    rtype = f.get("type", "")
    description = f.get("description", "").strip()
    link = safe_link(f.get("link", ""))
    mood_min = f.get("mood_min", type=int)
    mood_max = f.get("mood_max", type=int)
    if (not title or not description or rtype not in REC_TYPES
            or mood_min not in MOOD_LABELS or mood_max not in MOOD_LABELS
            or mood_min > mood_max):
        flash("Please fill in title, description, type and a valid mood "
              "range.", "danger")
    elif link is None:
        flash("The link must start with http://, https:// or /.", "danger")
    else:
        db = get_db()
        db.execute(
            "INSERT INTO recommendations "
            "(title, type, description, link, mood_min, mood_max) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (title, rtype, description, link, mood_min, mood_max))
        db.commit()
        flash("Suggestion added.", "success")
    return redirect(url_for("admin"))


@app.route("/admin/recommendations/<int:item_id>/delete", methods=["POST"])
@admin_required
def admin_rec_delete(item_id):
    db = get_db()
    db.execute("DELETE FROM recommendations WHERE id = ?", (item_id,))
    db.commit()
    flash("Suggestion removed.", "info")
    return redirect(url_for("admin"))

# ---------------------------------------------------------------------------
# Error pages
# ---------------------------------------------------------------------------


@app.errorhandler(403)
def forbidden(_e):
    return render_template("error.html", code=403,
                           message="You don't have access to this page."), 403


@app.errorhandler(404)
def not_found(_e):
    return render_template("error.html", code=404,
                           message="We couldn't find that page."), 404


if __name__ == "__main__":
    # Port 5001 so it does not clash with another Flask project on 5000.
    app.run(debug=True, port=5001)
