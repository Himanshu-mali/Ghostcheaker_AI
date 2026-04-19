import datetime as dt
import hashlib
import json
import os
import random
import sqlite3
import tempfile
import uuid
from functools import wraps

from flask import Flask, jsonify, request
from werkzeug.utils import secure_filename

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(APP_DIR, "ghostchecker.db")
TRIAL_DAYS = 7

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024 * 1024  # 1GB


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            trial_start_date TEXT NOT NULL,
            subscription_status TEXT NOT NULL DEFAULT 'trial',
            device_id TEXT,
            token TEXT
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS jobs (
            id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            result_json TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id)
        )
        """
    )
    conn.commit()
    conn.close()


def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def generate_token() -> str:
    return uuid.uuid4().hex + uuid.uuid4().hex


def is_trial_expired(user_row) -> bool:
    start = dt.datetime.fromisoformat(user_row["trial_start_date"]).date()
    return dt.date.today() > (start + dt.timedelta(days=TRIAL_DAYS))


def token_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return jsonify({"error": "Missing or invalid token"}), 401

        token = auth.split(" ", 1)[1]
        conn = get_db()
        user = conn.execute("SELECT * FROM users WHERE token = ?", (token,)).fetchone()
        conn.close()

        if not user:
            return jsonify({"error": "Unauthorized"}), 401

        request.user = user
        return fn(*args, **kwargs)

    return wrapper


def build_fake_result() -> dict:
    participant_count = random.randint(8, 30)
    names = [f"Participant {i + 1}" for i in range(participant_count)]

    present_target = max(1, int(participant_count * random.uniform(0.55, 0.8)))
    ghost_target = max(1, int(participant_count * random.uniform(0.1, 0.25)))
    absent_target = participant_count - present_target - ghost_target
    if absent_target < 0:
        absent_target = 0

    statuses = (
        ["present"] * present_target
        + ["ghost"] * ghost_target
        + ["absent"] * absent_target
    )
    while len(statuses) < participant_count:
        statuses.append("present")
    random.shuffle(statuses)

    participants = []
    for n, status in zip(names, statuses):
        duration = random.randint(2, 90)
        attention = random.randint(15, 100)
        if status == "absent":
            duration = 0
            attention = 0
        elif status == "ghost":
            attention = random.randint(5, 40)

        participants.append(
            {
                "name": n,
                "status": status,
                "duration_minutes": duration,
                "attention_score": attention,
            }
        )

    summary = {
        "total_participants": participant_count,
        "present_count": sum(p["status"] == "present" for p in participants),
        "ghost_count": sum(p["status"] == "ghost" for p in participants),
        "absent_count": sum(p["status"] == "absent" for p in participants),
    }

    return {"summary": summary, "participants": participants}


@app.post("/signup")
def signup():
    payload = request.get_json(silent=True) or {}
    email = (payload.get("email") or "").strip().lower()
    password = payload.get("password") or ""

    if not email or not password:
        return jsonify({"error": "Email and password are required"}), 400

    conn = get_db()
    try:
        conn.execute(
            """
            INSERT INTO users (email, password_hash, trial_start_date, subscription_status)
            VALUES (?, ?, ?, 'trial')
            """,
            (email, hash_password(password), dt.date.today().isoformat()),
        )
        conn.commit()
    except sqlite3.IntegrityError:
        conn.close()
        return jsonify({"error": "Email already registered"}), 409

    conn.close()
    return jsonify({"success": True, "message": "Signup successful"}), 201


@app.post("/login")
def login():
    payload = request.get_json(silent=True) or {}
    email = (payload.get("email") or "").strip().lower()
    password = payload.get("password") or ""
    device_id = (payload.get("device_id") or "").strip()

    if not email or not password or not device_id:
        return jsonify({"error": "Email, password, and device_id are required"}), 400

    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    if not user or user["password_hash"] != hash_password(password):
        conn.close()
        return jsonify({"error": "Invalid credentials"}), 401

    saved_device = user["device_id"]
    if saved_device and saved_device != device_id:
        conn.close()
        return jsonify({"error": "Account is restricted to one device"}), 403

    token = generate_token()
    conn.execute(
        "UPDATE users SET token = ?, device_id = COALESCE(device_id, ?) WHERE id = ?",
        (token, device_id, user["id"]),
    )
    conn.commit()

    updated_user = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
    conn.close()

    return jsonify(
        {
            "success": True,
            "token": token,
            "subscription_status": updated_user["subscription_status"],
            "trial_expired": is_trial_expired(updated_user),
        }
    )


@app.post("/upload")
@token_required
def upload_video():
    user = request.user

    if user["subscription_status"] != "paid" and is_trial_expired(user):
        return (
            jsonify(
                {
                    "error": "Trial expired. Payment required.",
                    "payment_required": True,
                }
            ),
            402,
        )

    if "video" not in request.files:
        return jsonify({"error": "No video file uploaded (field name: video)"}), 400

    file = request.files["video"]
    if not file.filename.lower().endswith(".mp4"):
        return jsonify({"error": "Only .mp4 is supported for MVP"}), 400

    safe_name = secure_filename(file.filename)
    temp_dir = tempfile.mkdtemp(prefix="ghostchecker_")
    temp_path = os.path.join(temp_dir, safe_name)
    file.save(temp_path)

    result = build_fake_result()
    job_id = uuid.uuid4().hex

    conn = get_db()
    conn.execute(
        "INSERT INTO jobs (id, user_id, created_at, result_json) VALUES (?, ?, ?, ?)",
        (job_id, user["id"], dt.datetime.utcnow().isoformat(), json.dumps(result)),
    )
    conn.commit()
    conn.close()

    # clean temp file after processing in MVP simulation
    try:
        os.remove(temp_path)
        os.rmdir(temp_dir)
    except OSError:
        pass

    return jsonify({"success": True, "job_id": job_id, "result": result})


@app.get("/results/<job_id>")
@token_required
def get_results(job_id):
    user = request.user
    conn = get_db()
    job = conn.execute(
        "SELECT * FROM jobs WHERE id = ? AND user_id = ?", (job_id, user["id"])
    ).fetchone()
    conn.close()

    if not job:
        return jsonify({"error": "Result not found"}), 404

    return jsonify(
        {
            "success": True,
            "job_id": job_id,
            "result": json.loads(job["result_json"]),
        }
    )


@app.get("/payment/status")
@token_required
def payment_status():
    user = request.user
    payment_required = user["subscription_status"] != "paid" and is_trial_expired(user)

    return jsonify(
        {
            "success": True,
            "subscription_status": user["subscription_status"],
            "trial_expired": is_trial_expired(user),
            "payment_required": payment_required,
            "message": "Please upgrade to continue uploads" if payment_required else "Access active",
        }
    )


@app.get("/health")
def health():
    return jsonify({"ok": True})


if __name__ == "__main__":
    init_db()
    app.run(debug=True, port=5000)
else:
    init_db()
