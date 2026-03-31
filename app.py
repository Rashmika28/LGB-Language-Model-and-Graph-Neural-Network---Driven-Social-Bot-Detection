from flask import Flask, render_template, request, redirect, session, send_file
import mysql.connector
from config import *
from ml.predictor import predict
import pandas as pd
import os

app = Flask(__name__)
app.secret_key = SECRET_KEY

# ===== DB CONNECT =====
def get_db():
    global db, cursor
    try:
        db.ping(reconnect=True, attempts=3, delay=2)
    except:
        db = mysql.connector.connect(
            host=MYSQL_HOST,
            user=MYSQL_USER,
            password=MYSQL_PASSWORD,
            database=MYSQL_DB
        )
        cursor = db.cursor(dictionary=True, buffered=True)
    return db, cursor


# INITIAL CONNECT
db, cursor = get_db()


# ===== LOGIN =====
@app.route("/", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        db, cursor = get_db()

        email = request.form.get("email")
        password = request.form.get("password")

        cursor.execute("SELECT * FROM users WHERE email=%s AND password=%s", (email, password))
        user = cursor.fetchone()

        if user:
            if user["is_verified"]:
                session["user"] = user
                return redirect("/dashboard")
            else:
                return "Wait for admin approval"

        return "Invalid login"

    return render_template("login.html")


# ===== LOGOUT =====
@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")


# ===== DASHBOARD =====
@app.route("/dashboard", methods=["GET", "POST"])
def dashboard():
    if "user" not in session:
        return redirect("/")

    db, cursor = get_db()

    result = None

    if request.method == "POST":
        tweet = request.form.get("tweet", "").strip()

        if tweet:
            label, conf = predict(tweet)

            cursor.execute(
                "INSERT INTO predictions (user_id, tweet, prediction, confidence) VALUES (%s,%s,%s,%s)",
                (session["user"]["id"], tweet, label, conf)
            )
            db.commit()

            result = (label, round(conf, 2))

    # STATS
    cursor.execute("SELECT prediction, COUNT(*) as count FROM predictions GROUP BY prediction")
    stats = cursor.fetchall()

    bot = human = 0
    for s in stats:
        if s["prediction"] == "Bot":
            bot = s["count"]
        else:
            human = s["count"]

    # TREND
    cursor.execute("SELECT DATE(created_at) as day, COUNT(*) as count FROM predictions GROUP BY day")
    trend = cursor.fetchall()

    trend_labels = [str(t["day"]) for t in trend] if trend else []
    trend_values = [t["count"] for t in trend] if trend else []

    # LENGTH
    cursor.execute("SELECT tweet FROM predictions")
    tweets = cursor.fetchall()

    short = medium = long = 0
    for t in tweets:
        l = len(t.get("tweet", ""))
        if l < 50:
            short += 1
        elif l < 100:
            medium += 1
        else:
            long += 1

    length_data = [short, medium, long]

    return render_template(
        "dashboard.html",
        result=result,
        user=session["user"],
        bot_count=bot,
        human_count=human,
        trend_labels=trend_labels,
        trend_values=trend_values,
        length_data=length_data
    )


# ===== PROFILE =====
@app.route("/profile", methods=["GET", "POST"])
def profile():
    if "user" not in session:
        return redirect("/")

    db, cursor = get_db()

    user_id = session["user"]["id"]

    if request.method == "POST":
        name = request.form.get("name", "")

        cursor.execute(
            "UPDATE users SET name=%s WHERE id=%s",
            (name, user_id)
        )
        db.commit()

    cursor.execute("SELECT * FROM users WHERE id=%s", (user_id,))
    user = cursor.fetchone()

    return render_template("profile.html", user=user)


# ===== HISTORY =====
@app.route("/history")
def history():
    if "user" not in session:
        return redirect("/")

    db, cursor = get_db()

    user_id = session["user"]["id"]

    cursor.execute(
        "SELECT * FROM predictions WHERE user_id=%s ORDER BY created_at DESC",
        (user_id,)
    )
    data = cursor.fetchall()

    return render_template("history.html", data=data)


# ===== ADMIN (LOGIN + DASHBOARD SAME PAGE) =====
@app.route("/admin", methods=["GET", "POST"])
def admin():
    db, cursor = get_db()

    # LOGIN
    if "admin" not in session:
        error = None

        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "").strip()

            if username == "admin" and password == "admin123":
                session["admin"] = True
                return redirect("/admin")
            else:
                error = "Invalid credentials"

        return render_template("admin.html", login=True, error=error)

    # LOGOUT
    if request.args.get("logout") == "1":
        session.pop("admin", None)
        return redirect("/admin")

    # SEARCH
    search = request.args.get("search", "").strip()

    query = "SELECT * FROM users WHERE 1=1"
    params = []

    if search:
        query += " AND email LIKE %s"
        params.append(f"%{search}%")

    cursor.execute(query, tuple(params))
    users = cursor.fetchall()
    total_users = len(users)

    # ===== USER SPECIFIC ANALYTICS =====
    user_stats = None

    if search:
        cursor.execute("SELECT id FROM users WHERE email LIKE %s", (f"%{search}%",))
        user_data = cursor.fetchone()

        if user_data:
            user_id = user_data["id"]

            # BOT vs HUMAN
            cursor.execute("""
                SELECT prediction, COUNT(*) as count 
                FROM predictions 
                WHERE user_id=%s 
                GROUP BY prediction
            """, (user_id,))
            stats = cursor.fetchall()

            bot_u = human_u = 0
            for s in stats:
                if s["prediction"] == "Bot":
                    bot_u = s["count"]
                else:
                    human_u = s["count"]

            # USER TREND GRAPH
            cursor.execute("""
                SELECT DATE(created_at) as day, COUNT(*) as count
                FROM predictions
                WHERE user_id=%s
                GROUP BY day ORDER BY day ASC
            """, (user_id,))
            trend = cursor.fetchall()

            trend_labels = [str(t["day"]) for t in trend] if trend else []
            trend_values = [t["count"] for t in trend] if trend else []

            # HISTORY
            cursor.execute("""
                SELECT tweet, prediction, confidence
                FROM predictions
                WHERE user_id=%s
                ORDER BY created_at DESC LIMIT 10
            """, (user_id,))
            history = cursor.fetchall()

            # LATEST
            latest = history[0] if history else None

            user_stats = {
                "bot": bot_u,
                "human": human_u,
                "trend_labels": trend_labels,
                "trend_values": trend_values,
                "history": history,
                "latest": latest
            }

    # GLOBAL STATS
    cursor.execute("SELECT prediction, COUNT(*) as count FROM predictions GROUP BY prediction")
    stats = cursor.fetchall()

    bot_count = human_count = 0
    for s in stats:
        if s["prediction"] == "Bot":
            bot_count = s["count"]
        elif s["prediction"] == "Human":
            human_count = s["count"]

    # GLOBAL TREND
    cursor.execute("""
        SELECT DATE(created_at) as day, COUNT(*) as count 
        FROM predictions 
        GROUP BY day ORDER BY day ASC
    """)
    trend_data = cursor.fetchall()

    return render_template(
        "admin.html",
        login=False,
        users=users,
        total_users=total_users,
        bot_count=bot_count,
        human_count=human_count,
        trend_data=trend_data,
        user_stats=user_stats
    )

# ===== APPROVE =====
@app.route("/approve/<int:id>")
def approve(id):
    db, cursor = get_db()
    cursor.execute("UPDATE users SET is_verified=1 WHERE id=%s", (id,))
    db.commit()
    return redirect("/admin")


# ===== DELETE =====
@app.route("/delete/<int:id>")
def delete_user(id):
    db, cursor = get_db()
    cursor.execute("DELETE FROM users WHERE id=%s", (id,))
    db.commit()
    return redirect("/admin")


# ===== EXPORT =====
@app.route("/export")
def export():
    db, cursor = get_db()

    cursor.execute("SELECT * FROM predictions")
    data = cursor.fetchall()

    if not data:
        return "No data"

    df = pd.DataFrame(data)
    file = "predictions.csv"
    df.to_csv(file, index=False)

    return send_file(file, as_attachment=True)


# ===== RUN =====
if __name__ == "__main__":
    app.run(debug=True)