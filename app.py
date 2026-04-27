"""
College Event Registration System
Backend: Python Flask
Database: SQLite (SQL)
"""

from flask import Flask, request, jsonify, render_template, send_from_directory
from flask_cors import CORS
import sqlite3
import os
from datetime import datetime, date

app = Flask(__name__, template_folder='templates', static_folder='static')
CORS(app)

DB_PATH = os.path.join(os.path.dirname(__file__), 'events.db')

# ─────────────────────────────────────────
#  DATABASE SETUP
# ─────────────────────────────────────────

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row          # rows behave like dicts
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Create tables and seed initial data if empty."""
    with get_db() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS events (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                name          TEXT    NOT NULL,
                type          TEXT    NOT NULL,
                event_date    TEXT    NOT NULL,
                venue         TEXT    NOT NULL,
                total_seats   INTEGER NOT NULL,
                color         TEXT    NOT NULL DEFAULT 'purple'
            );

            CREATE TABLE IF NOT EXISTS registrations (
                id                  INTEGER PRIMARY KEY AUTOINCREMENT,
                name                TEXT    NOT NULL,
                email               TEXT    NOT NULL,
                phone               TEXT    NOT NULL,
                department          TEXT    NOT NULL,
                event_id            INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
                registration_date   TEXT    NOT NULL DEFAULT (date('now'))
            );

            CREATE INDEX IF NOT EXISTS idx_reg_email    ON registrations(email);
            CREATE INDEX IF NOT EXISTS idx_reg_event    ON registrations(event_id);
        """)

        # Seed events only if table is empty
        count = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        if count == 0:
            seed_events = [
                ('Tech Symposium 2025',      'Technical',   '2025-02-15', 'Auditorium A',    80,  'purple'),
                ('Cultural Fest — Utsav',    'Cultural',    '2025-02-22', 'Open Air Stage',  150, 'teal'),
                ('Hackathon 48H',            'Competition', '2025-03-01', 'Lab Block 3',     60,  'coral'),
                ('Business Plan Pitch',      'Management',  '2025-03-08', 'Seminar Hall B',  40,  'gold'),
                ('Sports Meet 2025',         'Sports',      '2025-03-15', 'Sports Complex',  80,  'blue'),
                ('Art & Photography Expo',   'Arts',        '2025-03-22', 'Gallery Hall',    40,  'green'),
            ]
            conn.executemany(
                "INSERT INTO events (name, type, event_date, venue, total_seats, color) VALUES (?,?,?,?,?,?)",
                seed_events
            )

        # Seed registrations only if empty
        reg_count = conn.execute("SELECT COUNT(*) FROM registrations").fetchone()[0]
        if reg_count == 0:
            seed_regs = [
                ('Arjun Mehta',  'arjun.m@college.edu',  '9876543210', 'Computer Science',           1, '2025-01-10'),
                ('Priya Sharma', 'priya.s@college.edu',  '9123456789', 'Arts & Humanities',           2, '2025-01-12'),
                ('Rohit Nair',   'rohit.n@college.edu',  '9988776655', 'Mechanical Engineering',      5, '2025-01-14'),
            ]
            conn.executemany(
                "INSERT INTO registrations (name, email, phone, department, event_id, registration_date) VALUES (?,?,?,?,?,?)",
                seed_regs
            )
        conn.commit()


# ─────────────────────────────────────────
#  HELPER
# ─────────────────────────────────────────

def row_to_dict(row):
    return dict(row) if row else None


def filled_seats(conn, event_id):
    return conn.execute(
        "SELECT COUNT(*) FROM registrations WHERE event_id = ?", (event_id,)
    ).fetchone()[0]


# ─────────────────────────────────────────
#  ROUTES — FRONTEND
# ─────────────────────────────────────────

@app.route('/')
def index():
    return render_template('index.html')


# ─────────────────────────────────────────
#  API — EVENTS
# ─────────────────────────────────────────

@app.route('/api/events', methods=['GET'])
def get_events():
    """Return all events with live seat counts."""
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM events ORDER BY event_date").fetchall()
        events = []
        for r in rows:
            ev = row_to_dict(r)
            ev['filled'] = filled_seats(conn, ev['id'])
            ev['available'] = ev['total_seats'] - ev['filled']
            events.append(ev)
    return jsonify(events)


@app.route('/api/events/<int:event_id>', methods=['GET'])
def get_event(event_id):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
        if not row:
            return jsonify({'error': 'Event not found'}), 404
        ev = row_to_dict(row)
        ev['filled'] = filled_seats(conn, event_id)
        ev['available'] = ev['total_seats'] - ev['filled']
    return jsonify(ev)


# ─────────────────────────────────────────
#  API — REGISTRATIONS
# ─────────────────────────────────────────

@app.route('/api/registrations', methods=['GET'])
def get_registrations():
    """
    List registrations with optional filters:
      ?search=   — name / email / department
      ?event_id= — filter by event
      ?dept=     — filter by department
    """
    search   = request.args.get('search', '').strip().lower()
    event_id = request.args.get('event_id', '')
    dept     = request.args.get('dept', '')

    sql = """
        SELECT r.id, r.name, r.email, r.phone, r.department,
               r.registration_date, r.event_id,
               e.name AS event_name, e.color AS event_color
        FROM   registrations r
        JOIN   events e ON e.id = r.event_id
        WHERE  1=1
    """
    params = []

    if search:
        sql += " AND (LOWER(r.name) LIKE ? OR LOWER(r.email) LIKE ? OR LOWER(r.department) LIKE ?)"
        like = f"%{search}%"
        params += [like, like, like]

    if event_id:
        sql += " AND r.event_id = ?"
        params.append(event_id)

    if dept:
        sql += " AND r.department = ?"
        params.append(dept)

    sql += " ORDER BY r.id DESC"

    with get_db() as conn:
        rows = conn.execute(sql, params).fetchall()

    return jsonify([row_to_dict(r) for r in rows])


@app.route('/api/registrations', methods=['POST'])
def create_registration():
    """INSERT a new registration after validation."""
    data = request.get_json(force=True)

    name       = (data.get('name') or '').strip()
    email      = (data.get('email') or '').strip().lower()
    phone      = (data.get('phone') or '').strip().replace(' ', '')
    department = (data.get('department') or '').strip()
    event_id   = data.get('event_id')

    # ── Server-side validation ──
    errors = {}
    if not name or len(name) < 2:
        errors['name'] = 'Full name is required (min 2 characters).'
    if not email or '@' not in email:
        errors['email'] = 'A valid email address is required.'
    if not phone or not phone.isdigit() or len(phone) != 10:
        errors['phone'] = 'Phone must be exactly 10 digits.'
    if not department:
        errors['department'] = 'Department is required.'
    if not event_id:
        errors['event_id'] = 'Please select an event.'

    if errors:
        return jsonify({'errors': errors}), 422

    with get_db() as conn:
        # Check event exists and has seats
        event = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
        if not event:
            return jsonify({'errors': {'event_id': 'Event not found.'}}), 404

        seats_taken = filled_seats(conn, event_id)
        if seats_taken >= event['total_seats']:
            return jsonify({'errors': {'event_id': 'This event is fully booked.'}}), 409

        # Duplicate check — same email + event
        dup = conn.execute(
            "SELECT id FROM registrations WHERE email = ? AND event_id = ?",
            (email, event_id)
        ).fetchone()
        if dup:
            return jsonify({'errors': {'email': 'This email is already registered for this event.'}}), 409

        today_str = date.today().isoformat()
        cursor = conn.execute(
            """INSERT INTO registrations (name, email, phone, department, event_id, registration_date)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (name, email, phone, department, event_id, today_str)
        )
        new_id = cursor.lastrowid
        conn.commit()

        reg = conn.execute(
            """SELECT r.*, e.name AS event_name, e.color AS event_color
               FROM registrations r JOIN events e ON e.id = r.event_id
               WHERE r.id = ?""",
            (new_id,)
        ).fetchone()

    return jsonify(row_to_dict(reg)), 201


@app.route('/api/registrations/<int:reg_id>', methods=['PUT'])
def update_registration(reg_id):
    """UPDATE participant details (name, email, phone, department)."""
    data = request.get_json(force=True)

    name       = (data.get('name') or '').strip()
    email      = (data.get('email') or '').strip().lower()
    phone      = (data.get('phone') or '').strip().replace(' ', '')
    department = (data.get('department') or '').strip()

    errors = {}
    if not name or len(name) < 2:
        errors['name'] = 'Full name is required.'
    if not email or '@' not in email:
        errors['email'] = 'A valid email is required.'
    if not phone or not phone.isdigit() or len(phone) != 10:
        errors['phone'] = 'Phone must be exactly 10 digits.'
    if not department:
        errors['department'] = 'Department is required.'

    if errors:
        return jsonify({'errors': errors}), 422

    with get_db() as conn:
        row = conn.execute("SELECT * FROM registrations WHERE id = ?", (reg_id,)).fetchone()
        if not row:
            return jsonify({'error': 'Registration not found'}), 404

        conn.execute(
            "UPDATE registrations SET name=?, email=?, phone=?, department=? WHERE id=?",
            (name, email, phone, department, reg_id)
        )
        conn.commit()

        updated = conn.execute(
            """SELECT r.*, e.name AS event_name, e.color AS event_color
               FROM registrations r JOIN events e ON e.id = r.event_id
               WHERE r.id = ?""",
            (reg_id,)
        ).fetchone()

    return jsonify(row_to_dict(updated))


@app.route('/api/registrations/<int:reg_id>', methods=['DELETE'])
def delete_registration(reg_id):
    """DELETE a registration record."""
    with get_db() as conn:
        row = conn.execute("SELECT id FROM registrations WHERE id = ?", (reg_id,)).fetchone()
        if not row:
            return jsonify({'error': 'Registration not found'}), 404
        conn.execute("DELETE FROM registrations WHERE id = ?", (reg_id,))
        conn.commit()
    return jsonify({'message': f'Registration {reg_id} deleted successfully.'}), 200


# ─────────────────────────────────────────
#  API — STATS (for dashboard metrics)
# ─────────────────────────────────────────

@app.route('/api/stats', methods=['GET'])
def get_stats():
    today_str = date.today().isoformat()
    with get_db() as conn:
        total        = conn.execute("SELECT COUNT(*) FROM registrations").fetchone()[0]
        today_count  = conn.execute("SELECT COUNT(*) FROM registrations WHERE registration_date = ?", (today_str,)).fetchone()[0]
        dept_count   = conn.execute("SELECT COUNT(DISTINCT department) FROM registrations").fetchone()[0]
        total_seats  = conn.execute("SELECT SUM(total_seats) FROM events").fetchone()[0] or 0
        filled_total = conn.execute("SELECT COUNT(*) FROM registrations").fetchone()[0]
        seats_pct    = round((filled_total / total_seats * 100), 1) if total_seats else 0

        top_event_row = conn.execute("""
            SELECT e.name, COUNT(r.id) AS cnt
            FROM registrations r
            JOIN events e ON e.id = r.event_id
            GROUP BY r.event_id
            ORDER BY cnt DESC
            LIMIT 1
        """).fetchone()
        top_event = top_event_row['name'].split(' ')[0] if top_event_row else '—'

    return jsonify({
        'total_registrations': total,
        'today_registrations': today_count,
        'unique_departments':  dept_count,
        'seats_filled_pct':    seats_pct,
        'top_event':           top_event,
    })


# ─────────────────────────────────────────
#  ENTRY POINT
# ─────────────────────────────────────────

if __name__ == '__main__':
    init_db()
    print("\n✅  College Event Registration System")
    print("   Backend : Python Flask")
    print("   Database: SQLite  →  events.db")
    print("   Running  : http://127.0.0.1:5000\n")
    app.run(debug=True, port=5000)