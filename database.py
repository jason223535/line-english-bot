import sqlite3
import json
from datetime import date
from contextlib import contextmanager

import os
DB_PATH = os.getenv("DB_PATH", "/data/english_bot.db")


@contextmanager
def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    with get_conn() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                user_id     TEXT PRIMARY KEY,
                level       TEXT DEFAULT 'B1',
                notify_time TEXT DEFAULT '08:00',
                created_at  TEXT DEFAULT (date('now'))
            );

            CREATE TABLE IF NOT EXISTS word_progress (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id     TEXT NOT NULL,
                word        TEXT NOT NULL,
                status      TEXT DEFAULT 'new',   -- new / learned / review
                sent_date   TEXT,
                UNIQUE(user_id, word)
            );

            CREATE TABLE IF NOT EXISTS quiz_history (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id     TEXT NOT NULL,
                word        TEXT NOT NULL,
                quiz_type   TEXT,                 -- multiple / fill
                is_correct  INTEGER,
                answered_at TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS daily_word (
                user_id TEXT NOT NULL,
                word    TEXT NOT NULL,
                sent_date TEXT NOT NULL,
                PRIMARY KEY (user_id, sent_date)
            );
        """)


# ── 用戶 ──────────────────────────────────────────────
def get_or_create_user(user_id: str) -> dict:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
        if not row:
            conn.execute("INSERT INTO users(user_id) VALUES(?)", (user_id,))
            return {"user_id": user_id, "level": "B1", "notify_time": "08:00"}
        return dict(row)


def set_user_level(user_id: str, level: str):
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO users(user_id, level) VALUES(?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET level=excluded.level",
            (user_id, level),
        )


# ── 單字進度 ───────────────────────────────────────────
def mark_word(user_id: str, word: str, status: str):
    """status: learned | review"""
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO word_progress(user_id, word, status, sent_date) VALUES(?,?,?,?) "
            "ON CONFLICT(user_id, word) DO UPDATE SET status=excluded.status",
            (user_id, word, status, str(date.today())),
        )


def get_review_words(user_id: str) -> list[str]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT word FROM word_progress WHERE user_id=? AND status='review'",
            (user_id,),
        ).fetchall()
    return [r["word"] for r in rows]


def get_learned_words(user_id: str) -> list[str]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT word FROM word_progress WHERE user_id=? AND status='learned'",
            (user_id,),
        ).fetchall()
    return [r["word"] for r in rows]


# ── 每日單字 ───────────────────────────────────────────
def set_daily_word(user_id: str, word: str):
    today = str(date.today())
    with get_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO daily_word(user_id, word, sent_date) VALUES(?,?,?)",
            (user_id, word, today),
        )


def get_today_word(user_id: str) -> str | None:
    today = str(date.today())
    with get_conn() as conn:
        row = conn.execute(
            "SELECT word FROM daily_word WHERE user_id=? AND sent_date=?",
            (user_id, today),
        ).fetchone()
    return row["word"] if row else None


# ── 測驗紀錄 ───────────────────────────────────────────
def save_quiz_result(user_id: str, word: str, quiz_type: str, is_correct: bool):
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO quiz_history(user_id, word, quiz_type, is_correct) VALUES(?,?,?,?)",
            (user_id, word, quiz_type, int(is_correct)),
        )


def get_quiz_stats(user_id: str) -> dict:
    with get_conn() as conn:
        row = conn.execute(
            "SELECT COUNT(*) total, SUM(is_correct) correct FROM quiz_history WHERE user_id=?",
            (user_id,),
        ).fetchone()
    total = row["total"] or 0
    correct = row["correct"] or 0
    return {"total": total, "correct": correct, "rate": round(correct / total * 100) if total else 0}
