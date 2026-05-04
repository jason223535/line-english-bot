import os
from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI, Request, HTTPException
from linebot.v3 import WebhookHandler
from linebot.v3.exceptions import InvalidSignatureError
from linebot.v3.messaging import (
    ApiClient, Configuration, MessagingApi,
    ReplyMessageRequest, TextMessage
)
from linebot.v3.webhooks import MessageEvent, TextMessageContent, FollowEvent

import database as db
import word_service as ws
import quiz as qz
from scheduler import start_scheduler

from contextlib import asynccontextmanager

LINE_TOKEN  = os.getenv("LINE_CHANNEL_ACCESS_TOKEN", "")
LINE_SECRET = os.getenv("LINE_CHANNEL_SECRET", "")

handler = WebhookHandler(LINE_SECRET)


def get_api() -> MessagingApi:
    return MessagingApi(ApiClient(Configuration(access_token=LINE_TOKEN)))


def reply(reply_token: str, text: str):
    get_api().reply_message(ReplyMessageRequest(
        reply_token=reply_token,
        messages=[TextMessage(text=text)],
    ))


# ── 啟動 ──────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app):
    db.init_db()
    start_scheduler()
    yield

app = FastAPI(lifespan=lifespan)


# ── 健康檢查 ───────────────────────────────────────────
@app.get("/")
async def root():
    return {"status": "LINE English Bot is running!"}


# ── Webhook 入口 ───────────────────────────────────────
@app.post("/webhook")
@app.get("/webhook")
async def webhook(request: Request):
    print(f"[webhook] method={request.method} headers={dict(request.headers)}")
    signature = request.headers.get("X-Line-Signature", "")
    body = await request.body()
    print(f"[webhook] body={body[:200]}")
    if request.method == "POST":
        try:
            handler.handle(body.decode(), signature)
        except InvalidSignatureError:
            raise HTTPException(status_code=400, detail="Invalid signature")
        except Exception as e:
            print(f"[webhook error] {e}")
    return "OK"


# ── 加入好友 ───────────────────────────────────────────
@handler.add(FollowEvent)
def on_follow(event: FollowEvent):
    user_id = event.source.user_id
    db.get_or_create_user(user_id)
    reply(event.reply_token, WELCOME_MSG)


# ── 文字訊息 ───────────────────────────────────────────
@handler.add(MessageEvent, message=TextMessageContent)
def on_message(event: MessageEvent):
    user_id  = event.source.user_id
    text     = event.message.text.strip()
    token    = event.reply_token

    db.get_or_create_user(user_id)

    # 測驗作答中
    if qz.has_active_quiz(user_id):
        is_correct, msg = qz.check_answer(user_id, text)
        today_word = db.get_today_word(user_id)
        if today_word and not is_correct:
            db.mark_word(user_id, today_word, "review")
        if today_word:
            db.save_quiz_result(user_id, today_word, "multiple", is_correct)
        reply(token, msg)
        return

    # 程度設定
    if text in ("A1", "A2", "B1", "B2", "TOEIC", "學測"):
        db.set_user_level(user_id, text)
        reply(token, f"✅ 已設定程度為 **{text}**，明天起會依此程度推播單字！")
        return

    # 查詢單字
    if text.startswith("查 ") or text.startswith("查詢 "):
        word = text.split(" ", 1)[1].strip().lower()
        data = ws.fetch_word_data(word)
        if data:
            reply(token, ws.format_word_message(data))
        else:
            reply(token, f"❌ 找不到「{word}」，請確認拼字是否正確。")
        return

    # 已學會
    if text in ("✅ 已學會", "已學會", "learned"):
        word = db.get_today_word(user_id)
        if word:
            db.mark_word(user_id, word, "learned")
            reply(token, f"🎉 太棒了！**{word.upper()}** 已加入學會清單！")
        else:
            reply(token, "⚠️ 今天還沒有推播單字，請等待今日單字或輸入「今日單字」。")
        return

    # 再複習
    if text in ("🔄 再複習", "再複習", "review"):
        word = db.get_today_word(user_id)
        if word:
            db.mark_word(user_id, word, "review")
            reply(token, f"🔄 **{word.upper()}** 已加入複習清單，會定期再出現！")
        else:
            reply(token, "⚠️ 今天還沒有推播單字。")
        return

    # 開始測驗
    if text in ("📝 開始測驗", "測驗", "quiz"):
        word = db.get_today_word(user_id)
        if not word:
            reply(token, "⚠️ 今天還沒有推播單字，請等待或輸入「今日單字」。")
            return
        quiz_type = qz.get_quiz_type_from_input(text)
        msg = qz.start_quiz(user_id, word, quiz_type)
        reply(token, msg)
        return

    # 填空測驗
    if "填空" in text:
        word = db.get_today_word(user_id)
        if not word:
            reply(token, "⚠️ 今天還沒有推播單字。")
            return
        msg = qz.start_quiz(user_id, word, "fill")
        reply(token, msg)
        return

    # 複習清單
    if text in ("複習清單", "我的複習"):
        words = db.get_review_words(user_id)
        if words:
            reply(token, "🔄 你的複習清單：\n" + "\n".join(f"• {w.upper()}" for w in words))
        else:
            reply(token, "✅ 複習清單是空的，繼續保持！")
        return

    # 學習統計
    if text in ("統計", "我的成績", "成績"):
        stats = db.get_quiz_stats(user_id)
        reply(token, (
            f"📊 學習統計\n"
            f"測驗總次數：{stats['total']} 次\n"
            f"答對次數：{stats['correct']} 次\n"
            f"正確率：{stats['rate']}%"
        ))
        return

    # 今日單字（手動觸發）
    if text in ("今日單字", "單字", "word"):
        word = db.get_today_word(user_id)
        if not word:
            # 還沒推播就立即挑一個
            user = db.get_or_create_user(user_id)
            learned = db.get_learned_words(user_id)
            word = ws.pick_daily_word(user.get("level", "B1"), learned)
            db.set_daily_word(user_id, word)
        data = ws.fetch_word_data(word)
        if data:
            reply(token, ws.format_word_message(data))
        else:
            reply(token, "❌ 無法取得單字資料，請稍後再試。")
        return

    # 說明選單
    if text in ("說明", "幫助", "help", "?", "？"):
        reply(token, HELP_MSG)
        return

    # 預設回覆
    reply(token, f"不懂你的指令「{text}」\n\n" + HELP_MSG)


# ── 訊息模板 ───────────────────────────────────────────
WELCOME_MSG = (
    "👋 歡迎使用英文單字學習機器人！\n\n"
    "每天早上 08:00 會推播一個新單字給你 📚\n\n"
    "請先選擇你的程度：\n"
    "A1 / A2 / B1 / B2 / TOEIC / 學測\n\n"
    "直接輸入程度名稱即可設定，例如：B1"
)

HELP_MSG = (
    "📋 指令說明\n\n"
    "【單字】\n"
    "• 今日單字 → 查看今天的單字\n"
    "• 查 [單字] → 查詢任意單字\n\n"
    "【學習進度】\n"
    "• 已學會 → 標記今日單字已學會\n"
    "• 再複習 → 加入複習清單\n"
    "• 複習清單 → 查看待複習單字\n\n"
    "【測驗】\n"
    "• 測驗 → 選擇題測驗\n"
    "• 填空 → 填空題測驗\n\n"
    "【設定】\n"
    "• A1/A2/B1/B2/TOEIC/學測 → 設定程度\n"
    "• 統計 → 查看學習成績"
)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
