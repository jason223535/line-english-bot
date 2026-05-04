import os
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from linebot.v3.messaging import (
    ApiClient, Configuration, MessagingApi, PushMessageRequest, TextMessage
)
import database as db
import word_service as ws

LINE_TOKEN = os.getenv("LINE_CHANNEL_ACCESS_TOKEN", "")


def _get_line_api() -> MessagingApi:
    config = Configuration(access_token=LINE_TOKEN)
    return MessagingApi(ApiClient(config))


def push_daily_word(user_id: str):
    """推播每日單字給單一用戶"""
    user = db.get_or_create_user(user_id)
    level = user.get("level", "B1")

    # 避免重複推播同一天
    if db.get_today_word(user_id):
        return

    learned = db.get_learned_words(user_id)
    word = ws.pick_daily_word(level, learned)

    data = ws.fetch_word_data(word)
    if not data:
        return

    msg = ws.format_word_message(data)
    db.set_daily_word(user_id, word)

    try:
        api = _get_line_api()
        api.push_message(PushMessageRequest(
            to=user_id,
            messages=[TextMessage(text=msg)],
        ))
    except Exception as e:
        print(f"[scheduler] push failed for {user_id}: {e}")


def push_daily_word_all():
    """推播給所有用戶（排程觸發點）"""
    import sqlite3
    conn = sqlite3.connect(db.DB_PATH)
    rows = conn.execute("SELECT user_id FROM users").fetchall()
    conn.close()
    for (user_id,) in rows:
        push_daily_word(user_id)


def start_scheduler():
    scheduler = BackgroundScheduler(timezone="Asia/Taipei")
    scheduler.add_job(
        push_daily_word_all,
        CronTrigger(hour=8, minute=0, timezone="Asia/Taipei"),
        id="daily_word",
        replace_existing=True,
    )
    scheduler.start()
    print("[scheduler] 每日單字排程已啟動（每天 08:00 台灣時間）")
    return scheduler
