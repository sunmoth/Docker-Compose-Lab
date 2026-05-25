import os
import time
from datetime import datetime, timezone

import psycopg2
from flask import Flask, jsonify, request
from psycopg2.extras import RealDictCursor

app = Flask(__name__)
APP_VERSION = os.getenv("APP_VERSION", "1.0.0")


def get_db_connection():
    """Создаёт новое подключение к PostgreSQL, используя переменные окружения."""
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "db"),
        port=os.getenv("DB_PORT", "5432"),
        database=os.getenv("DB_NAME", "labdb"),
        user=os.getenv("DB_USER", "labuser"),
        password=os.getenv("DB_PASSWORD", "labpassword"),
        connect_timeout=3,
    )


def wait_for_database(max_attempts=30, delay_seconds=2):
    """Ждёт, пока PostgreSQL станет доступен для подключения."""
    for attempt in range(1, max_attempts + 1):
        try:
            with get_db_connection() as connection:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1;")
            print("Database is ready.", flush=True)
            return
        except Exception as error:
            print(
                f"Waiting for database... attempt {attempt}/{max_attempts}. Error: {error}",
                flush=True,
            )
            time.sleep(delay_seconds)
    raise RuntimeError("Database connection failed after waiting.")


def initialize_database():
    """Создаёт таблицу visits, если она ещё не существует."""
    with get_db_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS visits (
                    id SERIAL PRIMARY KEY,
                    client_ip TEXT,
                    user_agent TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                """
            )
        connection.commit()


@app.get("/")
def home():
    return """
    <h1>Docker Flask PostgreSQL Lab</h1>
    <p>Flask-приложение работает внутри Docker-контейнера.</p>
    <p>PostgreSQL работает в отдельном контейнере, а контейнеры общаются через Docker Compose network.</p>
    <ul>
      <li><a href="/health">/health</a> — проверка Flask и PostgreSQL</li>
      <li><a href="/visits">/visits</a> — добавить визит и показать последние записи</li>
      <li><a href="/visits/count">/visits/count</a> — общее количество визитов</li>
      <li><a href="/info">/info</a> — техническая информация о запуске</li>
    </ul>
    """


@app.get("/health")
def health():
    try:
        with get_db_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1;")
        database_status = "connected"
        status_code = 200
    except Exception as error:
        database_status = f"not connected: {error}"
        status_code = 503

    return (
        jsonify(
            {
                "status": "ok" if status_code == 200 else "error",
                "database": database_status,
                "app_version": APP_VERSION,
                "checked_at_utc": datetime.now(timezone.utc).isoformat(),
            }
        ),
        status_code,
    )


@app.get("/visits")
def visits():
    client_ip = request.headers.get("X-Forwarded-For", request.remote_addr)
    user_agent = request.headers.get("User-Agent", "unknown")

    with get_db_connection() as connection:
        with connection.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(
                """
                INSERT INTO visits (client_ip, user_agent)
                VALUES (%s, %s)
                RETURNING id, created_at;
                """,
                (client_ip, user_agent),
            )
            new_visit = cursor.fetchone()

            cursor.execute(
                """
                SELECT id, client_ip, user_agent, created_at
                FROM visits
                ORDER BY id DESC
                LIMIT 10;
                """
            )
            latest_visits = cursor.fetchall()
        connection.commit()

    return jsonify(
        {
            "status": "success",
            "new_visit": dict(new_visit),
            "latest_visits": [dict(row) for row in latest_visits],
        }
    )


@app.get("/visits/count")
def visits_count():
    with get_db_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM visits;")
            total = cursor.fetchone()[0]

    return jsonify({"total_visits": total})


@app.get("/info")
def info():
    return jsonify(
        {
            "app_version": APP_VERSION,
            "db_host_inside_compose_network": os.getenv("DB_HOST", "db"),
            "db_name": os.getenv("DB_NAME", "labdb"),
            "message": "В Docker Compose контейнеры обращаются друг к другу по имени сервиса, например db, а не localhost.",
        }
    )

@app.get("/hello/<name>")
def hello(name):
    return jsonify({"message": f"Hello, {name}"})

if __name__ == "__main__":
    wait_for_database()
    initialize_database()
    app.run(host="0.0.0.0", port=8000)
