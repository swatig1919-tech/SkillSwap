
import re
import sqlite3
import os
from datetime import date, timedelta
from urllib.parse import urlparse

from flask import (
    Flask, render_template, request,
    redirect, url_for, session, abort
)

from dotenv import load_dotenv

from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)

from database import create_tables, get_db_connection


# =====================================
# APPLICATION CONFIGURATION
# =====================================

load_dotenv()

app = Flask(__name__)

app.secret_key = os.getenv("SECRET_KEY")

if not app.secret_key:
    raise RuntimeError("SECRET_KEY is missing from .env")

app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

create_tables()


# =====================================
# DATABASE MIGRATIONS
# =====================================

def ensure_new_columns():

    connection = get_db_connection()

    try:

        columns = connection.execute(
            "PRAGMA table_info(learning_sessions)"
        ).fetchall()

        column_names = [column["name"] for column in columns]

        if "teacher_id" not in column_names:
            connection.execute("""
                ALTER TABLE learning_sessions
                ADD COLUMN teacher_id INTEGER
            """)

        if "completed" not in column_names:
            connection.execute("""
                ALTER TABLE learning_sessions
                ADD COLUMN completed INTEGER DEFAULT 0
            """)

        connection.commit()

    finally:
        connection.close()


ensure_new_columns()


# =====================================
# SKILL MATCHING FUNCTIONS
# =====================================

def parse_skills(skill_text):

    skills = re.split(r"[,;\n]", skill_text or "")

    result = {}

    for skill in skills:

        display_name = skill.strip()

        if display_name:
            normalized = display_name.casefold()
            result.setdefault(normalized, display_name)

    return result


def find_common_skills(first_skills, second_skills):

    first = parse_skills(first_skills)
    second = parse_skills(second_skills)

    common = set(first.keys()) & set(second.keys())

    return [first[skill] for skill in sorted(common)]


# =====================================
# TEACHER RATING AND BADGE FUNCTIONS
# =====================================

def get_teacher_stats(connection, teacher_id):

    result = connection.execute(
        """
        SELECT
            COUNT(*) AS total_ratings,
            ROUND(AVG(rating), 1) AS average_rating
        FROM teacher_ratings
        WHERE teacher_id = ?
        """,
        (teacher_id,)
    ).fetchone()

    total = result["total_ratings"]
    average = result["average_rating"] or 0

    badge = None

    if total >= 3:

        if average >= 4.6:
            badge = "Best Teacher"

        elif average >= 4.0:
            badge = "Better Teacher"

        elif average >= 3.0:
            badge = "Good Teacher"

    return {
        "total_ratings": total,
        "average_rating": average,
        "badge": badge
    }


# =====================================
# LEARNING STREAK FUNCTIONS
# =====================================

def record_learning_activity(connection, user_id, activity_type):

    if activity_type not in ["learning", "session"]:
        return

    today = date.today().isoformat()

    connection.execute(
        """
        INSERT OR IGNORE INTO learning_activities
        (user_id, activity_date, activity_type)
        VALUES (?, ?, ?)
        """,
        (user_id, today, activity_type)
    )


def get_learning_streak(connection, user_id):

    activity_dates = connection.execute(
        """
        SELECT DISTINCT activity_date
        FROM learning_activities
        WHERE user_id = ?
        ORDER BY activity_date DESC
        """,
        (user_id,)
    ).fetchall()

    dates = {
        date.fromisoformat(row["activity_date"])
        for row in activity_dates
    }

    if not dates:
        return 0

    today = date.today()

    if today in dates:
        current_day = today

    elif today - timedelta(days=1) in dates:
        current_day = today - timedelta(days=1)

    else:
        return 0

    streak = 0

    while current_day in dates:

        streak += 1
        current_day -= timedelta(days=1)

    return streak


# =====================================
# HOME PAGE
# =====================================

@app.route("/")
def home():

    return render_template("index.html")


# =====================================
# REGISTRATION
# =====================================

@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        teach = request.form.get("teach", "").strip()
        learn = request.form.get("learn", "").strip()

        if not all([name, email, password, teach, learn]):

            return render_template(
                "register.html",
                message="Please fill in all fields."
            )

        if len(password) < 8:

            return render_template(
                "register.html",
                message="Password must contain at least 8 characters."
            )

        connection = get_db_connection()

        try:

            existing_user = connection.execute(
                "SELECT id FROM users WHERE email = ?",
                (email,)
            ).fetchone()

            if existing_user:

                return render_template(
                    "register.html",
                    message="This email is already registered."
                )

            hashed_password = generate_password_hash(password)

            connection.execute(
                """
                INSERT INTO users
                (name, email, password, teach, learn)
                VALUES (?, ?, ?, ?, ?)
                """,
                (name, email, hashed_password, teach, learn)
            )

            connection.commit()

            return redirect(url_for("login"))

        except sqlite3.Error:

            return render_template(
                "register.html",
                message="Something went wrong. Please try again."
            )

        finally:
            connection.close()

    return render_template("register.html")


# =====================================
# LOGIN
# =====================================

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        connection = get_db_connection()

        try:

            user = connection.execute(
                "SELECT * FROM users WHERE email = ?",
                (email,)
            ).fetchone()

        finally:
            connection.close()

        if user and check_password_hash(user["password"], password):

            session.clear()
            session["user_id"] = user["id"]

            return redirect(url_for("dashboard"))

        return render_template(
            "login.html",
            message="Invalid email or password."
        )

    return render_template("login.html")


# =====================================
# STUDENT DASHBOARD
# =====================================

@app.route("/dashboard")
def dashboard():

    if "user_id" not in session:
        return redirect(url_for("login"))

    connection = get_db_connection()

    try:

        user = connection.execute(
            """
            SELECT id, name, email, teach, learn
            FROM users
            WHERE id = ?
            """,
            (session["user_id"],)
        ).fetchone()

        unread_count = connection.execute(
            """
            SELECT COUNT(*) AS total
            FROM notifications
            WHERE user_id = ? AND is_read = 0
            """,
            (session["user_id"],)
        ).fetchone()["total"]

        current_streak = get_learning_streak(
            connection, session["user_id"]
        )

        teacher_stats = get_teacher_stats(
            connection, session["user_id"]
        )

    finally:
        connection.close()

    if user is None:

        session.clear()
        return redirect(url_for("login"))

    return render_template(
        "dashboard.html",
        user=user,
        unread_count=unread_count,
        current_streak=current_streak,
        teacher_stats=teacher_stats
    )


# =====================================
# RECORD A LEARNING ACTIVITY
# =====================================

@app.route("/log_learning", methods=["POST"])
def log_learning():

    if "user_id" not in session:
        return redirect(url_for("login"))

    connection = get_db_connection()

    try:

        record_learning_activity(
            connection,
            session["user_id"],
            "learning"
        )

        connection.commit()

    finally:
        connection.close()

    return redirect(url_for("dashboard"))


# =====================================
# STUDENT PROFILE
# =====================================

@app.route("/profile", methods=["GET", "POST"])
def profile():

    if "user_id" not in session:
        return redirect(url_for("login"))

    connection = get_db_connection()

    try:

        if request.method == "POST":

            name = request.form.get("name", "").strip()
            teach = request.form.get("teach", "").strip()
            learn = request.form.get("learn", "").strip()

            if not all([name, teach, learn]):

                user = connection.execute(
                    "SELECT * FROM users WHERE id = ?",
                    (session["user_id"],)
                ).fetchone()

                return render_template(
                    "profile.html",
                    user=user,
                    message="Please fill in all fields."
                )

            connection.execute(
                """
                UPDATE users
                SET name = ?, teach = ?, learn = ?
                WHERE id = ?
                """,
                (name, teach, learn, session["user_id"])
            )

            connection.commit()

            return redirect(url_for("profile", updated=1))

        user = connection.execute(
            "SELECT * FROM users WHERE id = ?",
            (session["user_id"],)
        ).fetchone()

        if user is None:

            session.clear()
            return redirect(url_for("login"))

        teacher_stats = get_teacher_stats(
            connection, session["user_id"]
        )

        return render_template(
            "profile.html",
            user=user,
            updated=request.args.get("updated"),
            teacher_stats=teacher_stats
        )

    finally:
        connection.close()


# =====================================
# LOGOUT
# =====================================

@app.route("/logout", methods=["POST"])
def logout():

    session.clear()

    return redirect(url_for("login"))


# =====================================
# SKILL DISCOVERY AND MATCHING
# =====================================

@app.route("/matches")
def matches():

    if "user_id" not in session:
        return redirect(url_for("login"))

    selected_skill = request.args.get("skill", "").strip()

    connection = get_db_connection()

    try:

        current_user = connection.execute(
            "SELECT * FROM users WHERE id = ?",
            (session["user_id"],)
        ).fetchone()

        if current_user is None:

            session.clear()
            return redirect(url_for("login"))

        students = connection.execute(
            """
            SELECT id, name, email, teach, learn
            FROM users
            WHERE id != ?
            ORDER BY name
            """,
            (session["user_id"],)
        ).fetchall()

        matching_students = []

        for student in students:

            learning_matches = find_common_skills(
                current_user["learn"],
                student["teach"]
            )

            teaching_matches = find_common_skills(
                current_user["teach"],
                student["learn"]
            )

            if learning_matches or teaching_matches:

                mutual = bool(
                    learning_matches and teaching_matches
                )

                if mutual:
                    match_type = "Mutual Match"

                elif learning_matches:
                    match_type = "Learning Match"

                else:
                    match_type = "Teaching Match"

                stats = get_teacher_stats(
                    connection, student["id"]
                )

                matching_students.append({
                    "id": student["id"],
                    "name": student["name"],
                    "email": student["email"],
                    "learning_matches": learning_matches,
                    "teaching_matches": teaching_matches,
                    "mutual": mutual,
                    "match_type": match_type,
                    "teacher_stats": stats
                })

        matching_students.sort(
            key=lambda student: student["mutual"],
            reverse=True
        )

        skill_students = []

        if selected_skill:

            normalized_skill = selected_skill.casefold()

            for student in students:

                student_teaching_skills = parse_skills(
                    student["teach"]
                )

                if normalized_skill in student_teaching_skills:

                    stats = get_teacher_stats(
                        connection, student["id"]
                    )

                    skill_students.append({
                        "id": student["id"],
                        "name": student["name"],
                        "email": student["email"],
                        "teach": student["teach"],
                        "learn": student["learn"],
                        "selected_skill": student_teaching_skills[
                            normalized_skill
                        ],
                        "teacher_stats": stats
                    })

    finally:
        connection.close()

    return render_template(
        "matches.html",
        matches=matching_students,
        selected_skill=selected_skill,
        skill_students=skill_students
    )


# =====================================
# SEND SKILL SWAP REQUEST
# =====================================

@app.route("/send_request/<int:receiver_id>", methods=["POST"])
def send_request(receiver_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    sender_id = session["user_id"]

    if sender_id == receiver_id:
        return redirect(url_for("matches", status="invalid"))

    message = request.form.get("message", "").strip()

    if len(message) > 500:
        return redirect(url_for("matches", status="message_error"))

    connection = get_db_connection()

    try:

        receiver = connection.execute(
            "SELECT id FROM users WHERE id = ?",
            (receiver_id,)
        ).fetchone()

        if receiver is None:
            return redirect(url_for("matches", status="invalid"))

        existing_request = connection.execute(
            """
            SELECT id
            FROM connection_requests
            WHERE sender_id = ? AND receiver_id = ?
            """,
            (sender_id, receiver_id)
        ).fetchone()

        if existing_request:
            return redirect(url_for("matches", status="duplicate"))

        connection.execute(
            """
            INSERT INTO connection_requests
            (sender_id, receiver_id, message)
            VALUES (?, ?, ?)
            """,
            (sender_id, receiver_id, message)
        )

        sender = connection.execute(
            "SELECT name FROM users WHERE id = ?",
            (sender_id,)
        ).fetchone()

        connection.execute(
            """
            INSERT INTO notifications (user_id, message)
            VALUES (?, ?)
            """,
            (
                receiver_id,
                f"You have received a new skill swap request from {sender['name']}."
            )
        )

        connection.commit()

        return redirect(url_for("matches", status="sent"))

    finally:
        connection.close()


# =====================================
# VIEW INCOMING REQUESTS
# =====================================

@app.route("/requests")
def incoming_requests():

    if "user_id" not in session:
        return redirect(url_for("login"))

    connection = get_db_connection()

    try:

        requests_list = connection.execute(
            """
            SELECT
                connection_requests.id,
                connection_requests.message,
                connection_requests.status,
                connection_requests.created_at,
                users.name,
                users.email
            FROM connection_requests
            JOIN users
                ON connection_requests.sender_id = users.id
            WHERE connection_requests.receiver_id = ?
            ORDER BY connection_requests.created_at DESC
            """,
            (session["user_id"],)
        ).fetchall()

    finally:
        connection.close()

    return render_template(
        "requests.html",
        requests=requests_list
    )


# =====================================
# ACCEPT OR REJECT CONNECTION REQUEST
# =====================================

@app.route("/respond_request/<int:request_id>", methods=["POST"])
def respond_request(request_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    action = request.form.get("action")

    if action not in ["accepted", "rejected"]:
        return redirect(url_for("incoming_requests"))

    connection = get_db_connection()

    try:

        original_request = connection.execute(
            """
            SELECT sender_id
            FROM connection_requests
            WHERE id = ?
            AND receiver_id = ?
            AND status = 'pending'
            """,
            (request_id, session["user_id"])
        ).fetchone()

        if original_request is None:
            return redirect(url_for("incoming_requests"))

        sender_id = original_request["sender_id"]

        connection.execute(
            """
            UPDATE connection_requests
            SET status = ?
            WHERE id = ?
            AND receiver_id = ?
            AND status = 'pending'
            """,
            (action, request_id, session["user_id"])
        )

        receiver = connection.execute(
            "SELECT name FROM users WHERE id = ?",
            (session["user_id"],)
        ).fetchone()

        if action == "accepted":

            notification_message = (
                f"Your skill swap request has been accepted by {receiver['name']}!"
            )

        else:

            notification_message = (
                f"Your skill swap request has been rejected by {receiver['name']}."
            )

        connection.execute(
            """
            INSERT INTO notifications (user_id, message)
            VALUES (?, ?)
            """,
            (sender_id, notification_message)
        )

        connection.commit()

    finally:
        connection.close()

    return redirect(url_for("incoming_requests"))


# =====================================
# VIEW MY SENT REQUESTS
# =====================================

@app.route("/sent_requests")
def sent_requests():

    if "user_id" not in session:
        return redirect(url_for("login"))

    connection = get_db_connection()

    try:

        sent_list = connection.execute(
            """
            SELECT
                connection_requests.id,
                connection_requests.message,
                connection_requests.status,
                connection_requests.created_at,
                users.name,
                users.email
            FROM connection_requests
            JOIN users
                ON connection_requests.receiver_id = users.id
            WHERE connection_requests.sender_id = ?
            ORDER BY connection_requests.created_at DESC
            """,
            (session["user_id"],)
        ).fetchall()

    finally:
        connection.close()

    return render_template(
        "sent_requests.html",
        requests=sent_list
    )


# =====================================
# VIEW NOTIFICATIONS
# =====================================

@app.route("/notifications")
def view_notifications():

    if "user_id" not in session:
        return redirect(url_for("login"))

    connection = get_db_connection()

    try:

        notifications = connection.execute(
            """
            SELECT *
            FROM notifications
            WHERE user_id = ?
            ORDER BY created_at DESC
            """,
            (session["user_id"],)
        ).fetchall()

        connection.execute(
            """
            UPDATE notifications
            SET is_read = 1
            WHERE user_id = ? AND is_read = 0
            """,
            (session["user_id"],)
        )

        connection.commit()

    finally:
        connection.close()

    return render_template(
        "notifications.html",
        notifications=notifications
    )


# =====================================
# VIEW MY CONNECTIONS
# =====================================

@app.route("/connections")
def my_connections():

    if "user_id" not in session:
        return redirect(url_for("login"))

    connection = get_db_connection()

    try:

        connections = connection.execute(
            """
            SELECT DISTINCT
                users.id,
                users.name,
                users.email,
                users.teach,
                users.learn
            FROM connection_requests
            JOIN users
                ON (
                    users.id = connection_requests.sender_id
                    OR users.id = connection_requests.receiver_id
                )
            WHERE connection_requests.status = 'accepted'
            AND (
                connection_requests.sender_id = ?
                OR connection_requests.receiver_id = ?
            )
            AND users.id != ?
            ORDER BY users.name
            """,
            (
                session["user_id"],
                session["user_id"],
                session["user_id"]
            )
        ).fetchall()

        connections_with_stats = []

        for student in connections:

            student_data = dict(student)

            student_data["teacher_stats"] = get_teacher_stats(
                connection, student["id"]
            )

            connections_with_stats.append(student_data)

    finally:
        connection.close()

    return render_template(
        "connections.html",
        connections=connections_with_stats
    )


# =====================================
# STUDENT-TO-STUDENT CHAT
# =====================================

@app.route("/chat/<int:student_id>", methods=["GET", "POST"])
def chat(student_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    current_user_id = session["user_id"]

    if current_user_id == student_id:
        return redirect(url_for("my_connections"))

    connection = get_db_connection()

    try:

        chat_user = connection.execute(
            """
            SELECT id, name, email
            FROM users
            WHERE id = ?
            """,
            (student_id,)
        ).fetchone()

        if chat_user is None:
            return redirect(url_for("my_connections"))

        accepted_connection = connection.execute(
            """
            SELECT id
            FROM connection_requests
            WHERE status = 'accepted'
            AND (
                (sender_id = ? AND receiver_id = ?)
                OR
                (sender_id = ? AND receiver_id = ?)
            )
            """,
            (
                current_user_id,
                student_id,
                student_id,
                current_user_id
            )
        ).fetchone()

        if accepted_connection is None:
            return redirect(url_for("my_connections"))

        if request.method == "POST":

            message_text = request.form.get(
                "message", ""
            ).strip()

            if message_text and len(message_text) <= 2000:

                connection.execute(
                    """
                    INSERT INTO messages
                    (sender_id, receiver_id, message)
                    VALUES (?, ?, ?)
                    """,
                    (
                        current_user_id,
                        student_id,
                        message_text
                    )
                )

                connection.commit()

            return redirect(
                url_for("chat", student_id=student_id)
            )

        connection.execute(
            """
            UPDATE messages
            SET is_read = 1
            WHERE sender_id = ?
            AND receiver_id = ?
            AND is_read = 0
            """,
            (student_id, current_user_id)
        )

        connection.commit()

        messages = connection.execute(
            """
            SELECT *
            FROM messages
            WHERE
                (sender_id = ? AND receiver_id = ?)
                OR
                (sender_id = ? AND receiver_id = ?)
            ORDER BY created_at ASC, id ASC
            """,
            (
                current_user_id,
                student_id,
                student_id,
                current_user_id
            )
        ).fetchall()

    finally:
        connection.close()

    return render_template(
        "chat.html",
        chat_user=chat_user,
        messages=messages,
        current_user_id=current_user_id
    )


# =====================================
# SCHEDULE LEARNING SESSION WITH GOOGLE MEET
# =====================================

@app.route("/schedule_session/<int:student_id>", methods=["GET", "POST"])
def schedule_session(student_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    current_user_id = session["user_id"]

    if current_user_id == student_id:
        return redirect(url_for("my_connections"))

    connection = get_db_connection()

    try:

        student = connection.execute(
            """
            SELECT id, name
            FROM users
            WHERE id = ?
            """,
            (student_id,)
        ).fetchone()

        if student is None:
            return redirect(url_for("my_connections"))

        accepted_connection = connection.execute(
            """
            SELECT id
            FROM connection_requests
            WHERE status = 'accepted'
            AND (
                (sender_id = ? AND receiver_id = ?)
                OR
                (sender_id = ? AND receiver_id = ?)
            )
            """,
            (
                current_user_id,
                student_id,
                student_id,
                current_user_id
            )
        ).fetchone()

        if accepted_connection is None:
            return redirect(url_for("my_connections"))

        if request.method == "POST":

            skill = request.form.get("skill", "").strip()
            session_date = request.form.get("session_date", "").strip()
            session_time = request.form.get("session_time", "").strip()
            notes = request.form.get("notes", "").strip()
            meet_link = request.form.get("meet_link", "").strip()

            try:
                teacher_id = int(request.form.get("teacher_id", ""))
            except (TypeError, ValueError):
                teacher_id = 0

            if teacher_id not in [current_user_id, student_id]:

                return render_template(
                    "schedule_session.html",
                    student=student,
                    session_user_id=current_user_id,
                    today=date.today().isoformat(),
                    message="Please select a valid teacher."
                )

            if not all([skill, session_date, session_time, meet_link]):

                return render_template(
                    "schedule_session.html",
                    student=student,
                    session_user_id=current_user_id,
                    today=date.today().isoformat(),
                    message="Please fill in all required fields."
                )

            try:

                selected_date = date.fromisoformat(session_date)

                if selected_date < date.today():
                    raise ValueError

            except ValueError:

                return render_template(
                    "schedule_session.html",
                    student=student,
                    session_user_id=current_user_id,
                    today=date.today().isoformat(),
                    message="Please select a valid future date."
                )

            parsed_link = urlparse(meet_link)

            if not (
                parsed_link.scheme == "https"
                and parsed_link.netloc.lower() == "meet.google.com"
                and parsed_link.path.strip("/")
            ):

                return render_template(
                    "schedule_session.html",
                    student=student,
                    session_user_id=current_user_id,
                    today=date.today().isoformat(),
                    message="Please enter a valid Google Meet link."
                )

            if len(skill) > 100 or len(notes) > 500:

                return render_template(
                    "schedule_session.html",
                    student=student,
                    session_user_id=current_user_id,
                    today=date.today().isoformat(),
                    message="Please check the length of your entries."
                )

            connection.execute(
                """
                INSERT INTO learning_sessions
                (
                    sender_id,
                    receiver_id,
                    skill,
                    session_date,
                    session_time,
                    notes,
                    meet_link,
                    teacher_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    current_user_id,
                    student_id,
                    skill,
                    session_date,
                    session_time,
                    notes,
                    meet_link,
                    teacher_id
                )
            )

            sender = connection.execute(
                "SELECT name FROM users WHERE id = ?",
                (current_user_id,)
            ).fetchone()

            connection.execute(
                """
                INSERT INTO notifications (user_id, message)
                VALUES (?, ?)
                """,
                (
                    student_id,
                    f"{sender['name']} sent you a learning session invitation."
                )
            )

            connection.commit()

            return redirect(url_for("my_connections"))

    finally:
        connection.close()

    return render_template(
        "schedule_session.html",
        student=student,
        session_user_id=current_user_id,
        today=date.today().isoformat()
    )


# =====================================
# SESSION INVITATIONS
# =====================================

@app.route("/session_invitations")
def session_invitations():

    if "user_id" not in session:
        return redirect(url_for("login"))

    current_user_id = session["user_id"]

    connection = get_db_connection()

    try:

        invitations = connection.execute(
            """
            SELECT
                learning_sessions.*,
                users.name AS sender_name,
                teacher.name AS teacher_name
            FROM learning_sessions
            JOIN users
                ON learning_sessions.sender_id = users.id
            LEFT JOIN users AS teacher
                ON learning_sessions.teacher_id = teacher.id
            WHERE learning_sessions.receiver_id = ?
            ORDER BY learning_sessions.created_at DESC
            """,
            (current_user_id,)
        ).fetchall()

    finally:
        connection.close()

    return render_template(
        "session_invitations.html",
        invitations=invitations
    )


# =====================================
# RESPOND TO SESSION INVITATION
# =====================================

@app.route(
    "/respond_session/<int:session_id>/<action>",
    methods=["POST"]
)
def respond_session(session_id, action):

    if "user_id" not in session:
        return redirect(url_for("login"))

    if action not in ["accepted", "rejected"]:
        return redirect(url_for("session_invitations"))

    current_user_id = session["user_id"]

    connection = get_db_connection()

    try:

        invitation = connection.execute(
            """
            SELECT sender_id, skill
            FROM learning_sessions
            WHERE id = ?
            AND receiver_id = ?
            AND status = 'pending'
            """,
            (session_id, current_user_id)
        ).fetchone()

        if invitation is not None:

            connection.execute(
                """
                UPDATE learning_sessions
                SET status = ?
                WHERE id = ?
                AND receiver_id = ?
                AND status = 'pending'
                """,
                (action, session_id, current_user_id)
            )

            receiver = connection.execute(
                "SELECT name FROM users WHERE id = ?",
                (current_user_id,)
            ).fetchone()

            if action == "accepted":

                message = (
                    f"{receiver['name']} accepted your "
                    f"learning session invitation for {invitation['skill']}."
                )

            else:

                message = (
                    f"{receiver['name']} rejected your "
                    f"learning session invitation for {invitation['skill']}."
                )

            connection.execute(
                """
                INSERT INTO notifications (user_id, message)
                VALUES (?, ?)
                """,
                (invitation["sender_id"], message)
            )

            connection.commit()

    finally:
        connection.close()

    return redirect(url_for("session_invitations"))


# =====================================
# MARK SESSION AS COMPLETED
# =====================================

@app.route(
    "/complete_session/<int:session_id>",
    methods=["POST"]
)
def complete_session(session_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    current_user_id = session["user_id"]

    connection = get_db_connection()

    try:

        learning_session = connection.execute(
            """
            SELECT *
            FROM learning_sessions
            WHERE id = ?
            AND status = 'accepted'
            AND (
                sender_id = ?
                OR receiver_id = ?
            )
            """,
            (session_id, current_user_id, current_user_id)
        ).fetchone()

        if learning_session is None:
            return redirect(url_for("session_invitations"))

        if learning_session["completed"]:
            return redirect(url_for("session_invitations"))

        scheduled_date = date.fromisoformat(
            learning_session["session_date"]
        )

        if scheduled_date > date.today():
            return redirect(url_for("session_invitations"))

        connection.execute(
            """
            UPDATE learning_sessions
            SET completed = 1
            WHERE id = ?
            """,
            (session_id,)
        )

        # Record the completed session for both participants.
        record_learning_activity(
            connection,
            learning_session["sender_id"],
            "session"
        )

        record_learning_activity(
            connection,
            learning_session["receiver_id"],
            "session"
        )

        other_user_id = (
            learning_session["receiver_id"]
            if current_user_id == learning_session["sender_id"]
            else learning_session["sender_id"]
        )

        current_user = connection.execute(
            "SELECT name FROM users WHERE id = ?",
            (current_user_id,)
        ).fetchone()

        connection.execute(
            """
            INSERT INTO notifications (user_id, message)
            VALUES (?, ?)
            """,
            (
                other_user_id,
                f"{current_user['name']} marked the {learning_session['skill']} session as completed."
            )
        )

        connection.commit()

    finally:
        connection.close()

    return redirect(url_for("session_invitations"))


# =====================================
# RATE A TEACHER
# =====================================

@app.route(
    "/rate_teacher/<int:session_id>",
    methods=["GET", "POST"]
)
def rate_teacher(session_id):

    if "user_id" not in session:
        return redirect(url_for("login"))

    current_user_id = session["user_id"]

    connection = get_db_connection()

    try:

        learning_session = connection.execute(
            """
            SELECT
                learning_sessions.*,
                teacher.name AS teacher_name
            FROM learning_sessions
            JOIN users AS teacher
                ON learning_sessions.teacher_id = teacher.id
            WHERE learning_sessions.id = ?
            AND learning_sessions.completed = 1
            AND (
                learning_sessions.sender_id = ?
                OR learning_sessions.receiver_id = ?
            )
            """,
            (session_id, current_user_id, current_user_id)
        ).fetchone()

        if learning_session is None:
            return redirect(url_for("session_invitations"))

        teacher_id = learning_session["teacher_id"]

        # The teacher cannot rate themselves.
        if current_user_id == teacher_id:
            return redirect(url_for("session_invitations"))

        existing_rating = connection.execute(
            """
            SELECT id
            FROM teacher_ratings
            WHERE session_id = ?
            """,
            (session_id,)
        ).fetchone()

        if existing_rating:
            return redirect(url_for("session_invitations"))

        if request.method == "POST":

            try:
                rating = int(request.form.get("rating", ""))
            except (TypeError, ValueError):
                rating = 0

            review = request.form.get("review", "").strip()

            if rating not in [1, 2, 3, 4, 5]:

                return render_template(
                    "rate_teacher.html",
                    learning_session=learning_session,
                    message="Please select a rating between 1 and 5."
                )

            if len(review) > 500:

                return render_template(
                    "rate_teacher.html",
                    learning_session=learning_session,
                    message="Your review must be 500 characters or less."
                )

            connection.execute(
                """
                INSERT INTO teacher_ratings
                (
                    session_id,
                    teacher_id,
                    student_id,
                    rating,
                    review
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    teacher_id,
                    current_user_id,
                    rating,
                    review
                )
            )

            teacher_name = learning_session["teacher_name"]

            connection.execute(
                """
                INSERT INTO notifications (user_id, message)
                VALUES (?, ?)
                """,
                (
                    teacher_id,
                    f"You received a new teacher rating from a student."
                )
            )

            connection.commit()

            return redirect(url_for("session_invitations"))

        return render_template(
            "rate_teacher.html",
            learning_session=learning_session
        )

    finally:
        connection.close()


# =====================================
# RUN APPLICATION
# =====================================

if __name__ == "__main__":

    app.run(debug=True)
