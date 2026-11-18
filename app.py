
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify
import datetime
import sqlite3


app = Flask(__name__)
app.secret_key = "dev-secret-key"

DATABASE = "fitness.db"


def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    cursor = conn.cursor()

    # Stores workout sessions
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS workouts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            name TEXT NOT NULL,
            muscle_groups TEXT
        )
    """)

    # Stores exercises belonging to a workout
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS exercises (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            workout_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            sets INTEGER NOT NULL,
            weight TEXT,
            repetitions TEXT,
            FOREIGN KEY (workout_id) REFERENCES workouts(id)
        )
    """)

    # Stores weekly goal and streak
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS settings (
            id INTEGER PRIMARY KEY,
            weekly_goal INTEGER DEFAULT 3,
            streak INTEGER DEFAULT 0
        )
    """)

    # Create default settings if they don't exist
    cursor.execute("""
        INSERT OR IGNORE INTO settings (id, weekly_goal, streak)
        VALUES (1, 3, 0)
    """)

    conn.commit()
    conn.close()

    update_streak()


def get_weekly_goal():
    conn = get_db()
    goal = conn.execute(
        "SELECT weekly_goal FROM settings WHERE id = 1"
    ).fetchone()
    conn.close()

    return goal["weekly_goal"] if goal else 3


def get_current_week_workouts():
    conn = get_db()

    today = datetime.date.today()
    start_of_week = today - datetime.timedelta(days=today.weekday())
    end_of_week = start_of_week + datetime.timedelta(days=6)

    result = conn.execute("""
        SELECT COUNT(*) AS count
        FROM workouts
        WHERE date BETWEEN ? AND ?
    """, (
        start_of_week.strftime("%Y-%m-%d"),
        end_of_week.strftime("%Y-%m-%d")
    )).fetchone()

    conn.close()
    return result["count"]


def update_streak():
    conn = get_db()

    settings = conn.execute(
        "SELECT weekly_goal FROM settings WHERE id = 1"
    ).fetchone()

    if not settings:
        conn.close()
        return

    weekly_goal = settings["weekly_goal"]
    streak = 0
    current_date = datetime.date.today()

    while True:
        start_of_week = current_date - datetime.timedelta(
            days=current_date.weekday()
        )
        end_of_week = start_of_week + datetime.timedelta(days=6)

        result = conn.execute("""
            SELECT COUNT(*) AS count
            FROM workouts
            WHERE date BETWEEN ? AND ?
        """, (
            start_of_week.strftime("%Y-%m-%d"),
            end_of_week.strftime("%Y-%m-%d")
        )).fetchone()

        workouts_this_week = result["count"]

        if workouts_this_week >= weekly_goal:
            streak += 1
            current_date = start_of_week - datetime.timedelta(days=1)
        else:
            break

    conn.execute(
        "UPDATE settings SET streak = ? WHERE id = 1",
        (streak,)
    )

    conn.commit()
    conn.close()


@app.route("/", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        new_goal = request.form.get("weekly_goal", "").strip()

        if new_goal:
            try:
                new_goal = int(new_goal)

                if not 1 <= new_goal <= 14:
                    flash("Седмичната цел трябва да е между 1 и 14.")
                    return redirect(url_for("index"))

                conn = get_db()
                conn.execute(
                    "UPDATE settings SET weekly_goal = ? WHERE id = 1",
                    (new_goal,)
                )
                conn.commit()
                conn.close()

                update_streak()
                flash("Седмичната цел е актуализирана успешно!")

            except ValueError:
                flash("Моля, въведи валидна седмична цел.")

        return redirect(url_for("index"))

    conn = get_db()

    workouts = conn.execute("""
        SELECT *
        FROM workouts
        ORDER BY date DESC, id DESC
    """).fetchall()

    streak_row = conn.execute(
        "SELECT streak FROM settings WHERE id = 1"
    ).fetchone()

    streak = streak_row["streak"] if streak_row else 0
    conn.close()

    weekly_goal = get_weekly_goal()
    current_week_workouts = get_current_week_workouts()

    return render_template(
        "index.html",
        sessions=workouts,
        weekly_goal=weekly_goal,
        current_week_workouts=current_week_workouts,
        streak=streak
    )


@app.route("/add_session", methods=["GET", "POST"])
def add_session():
    if request.method == "POST":
        date = datetime.datetime.strptime(
            request.form["date"], "%Y-%m-%d"
        ).strftime("%Y-%m-%d")

        name = request.form["name"]
        muscle_groups = request.form["muscle_groups"]

        exercise_names = request.form.getlist("exercise_name")
        sets_list = request.form.getlist("sets")
        weights = request.form.getlist("weight")
        repetitions = request.form.getlist("repetitions")

        conn = get_db()
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO workouts (date, name, muscle_groups)
            VALUES (?, ?, ?)
        """, (date, name, muscle_groups))

        workout_id = cursor.lastrowid
        position = 0

        for i in range(len(exercise_names)):
            exercise_name = exercise_names[i]
            sets = int(sets_list[i])

            exercise_weights = weights[position:position + sets]
            exercise_repetitions = repetitions[position:position + sets]

            cursor.execute("""
                INSERT INTO exercises
                (workout_id, name, sets, weight, repetitions)
                VALUES (?, ?, ?, ?, ?)
            """, (
                workout_id,
                exercise_name,
                sets,
                ",".join(exercise_weights),
                ",".join(exercise_repetitions)
            ))

            position += sets

        conn.commit()
        conn.close()

        update_streak()

        flash("Workout session added successfully!")
        return redirect(url_for("index"))

    return render_template("add_session.html")


@app.route("/add_exercise", methods=["POST"])
def add_exercise_api():
    data = request.get_json()

    if not data:
        return jsonify({
            "message": "No exercise provided!"
        }), 400

    exercise = data.get("exercise")

    if exercise:
        return jsonify({
            "message": "Exercise received!",
            "exercise": exercise
        }), 201

    return jsonify({
        "message": "No exercise provided!"
    }), 400


@app.route("/history")
def history():
    conn = get_db()

    workouts = conn.execute("""
        SELECT *
        FROM workouts
        ORDER BY date DESC, id DESC
    """).fetchall()

    workout_data = []

    for workout in workouts:
        exercises = conn.execute("""
            SELECT *
            FROM exercises
            WHERE workout_id = ?
        """, (workout["id"],)).fetchall()

        workout_data.append({
            "id": workout["id"],
            "date": workout["date"],
            "name": workout["name"],
            "muscle_groups": workout["muscle_groups"],
            "exercises": exercises
        })

    conn.close()

    return render_template("history.html", workouts=workout_data)


if __name__ == "__main__":
    init_db()
    app.run(debug=True)
