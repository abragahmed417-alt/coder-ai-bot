"""Flask webhook endpoint and Telegram conversation logic."""
import hmac
from flask import Flask, request, jsonify
import requests

from config import (
    TELEGRAM_BOT_TOKEN,
    WEBHOOK_SECRET,
    RENDER_EXTERNAL_URL,
)
from gemini_service import generate_flashcards
from telegram_service import (
    send_message, answer_callback, edit_message, telegram_request
)

app = Flask(__name__)

# Simple in-memory storage for a classroom/demo project.
# Pending lectures and generated cards are cleared if the service restarts.
user_sessions = {}

def set_webhook():
    if not TELEGRAM_BOT_TOKEN:
        print("TELEGRAM_BOT_TOKEN is missing.")
        return False
    if not RENDER_EXTERNAL_URL:
        print("RENDER_EXTERNAL_URL is not available yet.")
        return False

    webhook_url = f"{RENDER_EXTERNAL_URL.rstrip('/')}/webhook"
    telegram_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/setWebhook"
    payload = {"url": webhook_url}
    if WEBHOOK_SECRET:
        payload["secret_token"] = WEBHOOK_SECRET

    try:
        response = requests.post(telegram_url, json=payload, timeout=20)
        response.raise_for_status()
        result = response.json()
        print("setWebhook:", result)
        return bool(result.get("ok"))
    except requests.RequestException as exc:
        print("Webhook registration failed:", exc)
        return False

def _show_card(chat_id, message_id, cards, index, reveal=False):
    card = cards[index]
    text = (
        f"📚 بطاقة {index + 1} من {len(cards)}\n\n"
        f"❓ السؤال:\n{card['question']}"
    )
    if reveal:
        text += f"\n\n✅ الإجابة:\n{card['answer']}"

    buttons = []
    if not reveal:
        buttons.append([{"text": "👁 إظهار الإجابة", "callback_data": f"show:{index}"}])
    else:
        buttons.append([{"text": "📋 عرض الإجابة كنص", "callback_data": f"copy:{index}"}])

    if index + 1 < len(cards):
        buttons.append([{"text": "➡️ البطاقة التالية", "callback_data": f"next:{index + 1}"}])
    else:
        buttons.append([{"text": "🏁 انتهيت من المراجعة", "callback_data": "finish"}])

    markup = {"inline_keyboard": buttons}
    if message_id is None:
        send_message(chat_id, text, markup)
    else:
        edit_message(chat_id, message_id, text, markup)

def handle_message(message):
    chat_id = message["chat"]["id"]
    text = (message.get("text") or "").strip()
    if not text:
        send_message(chat_id, "أرسلي نص المحاضرة كنص مكتوب حتى أستطيع إنشاء البطاقات.")
        return

    if text == "/start":
        user_sessions[chat_id] = {"stage": "lecture"}
        send_message(
            chat_id,
            "مرحباً بك في StudyCards AI 🎓\n\n"
            "أرسل نص المحاضرة، وسأحوّله إلى بطاقات سؤال وجواب للمراجعة."
        )
        return

    if text == "/help":
        send_message(chat_id, "أرسل /start للبدء، ثم أرسل نص المحاضرة وحدد عدد البطاقات.")
        return

    session = user_sessions.setdefault(chat_id, {"stage": "lecture"})
    if session.get("stage") == "count":
        try:
            count = int(text)
            if not 1 <= count <= 20:
                raise ValueError
        except ValueError:
            send_message(chat_id, "من فضلك أرسل رقماً من 1 إلى 20.")
            return

        send_message(chat_id, "⏳ أعمل الآن على إعداد بطاقات المراجعة...")
        try:
            cards = generate_flashcards(session["lecture"], count)
            session.update({"stage": "cards", "cards": cards})
            send_message(chat_id, f"تم إنشاء {len(cards)} بطاقة بنجاح! لنبدأ المراجعة 👇")
            _show_card(chat_id, None, cards, 0)
        except Exception as exc:
            print("Flashcard generation error:", exc)
            session["stage"] = "lecture"
            send_message(chat_id, "حدث خطأ أثناء إنشاء البطاقات. تأكد من إعداد Gemini API ثم أرسل /start للمحاولة مجدداً.")
        return

    session["lecture"] = text
    session["stage"] = "count"
    send_message(chat_id, "كم بطاقة تريد؟ أرسل رقماً من 1 إلى 20.")

def handle_callback(callback):
    query_id = callback["id"]
    data = callback.get("data", "")
    message = callback.get("message", {})
    chat_id = message.get("chat", {}).get("id")
    message_id = message.get("message_id")
    session = user_sessions.get(chat_id, {})
    cards = session.get("cards", [])

    try:
        if data == "finish":
            answer_callback(query_id, "بالتوفيق في المراجعة!")
            edit_message(chat_id, message_id, "🎉 انتهت البطاقات! أرسل /start لإنشاء مجموعة جديدة.")
            return
        action, value = data.split(":", 1)
        index = int(value)
        if not cards or index >= len(cards):
            answer_callback(query_id, "انتهت الجلسة. أرسل /start للبدء من جديد.")
            return
        answer_callback(query_id)
        if action == "show":
            _show_card(chat_id, message_id, cards, index, reveal=True)
        elif action == "next":
            _show_card(chat_id, message_id, cards, index, reveal=False)
        elif action == "copy":
            answer = cards[index]["answer"]
            send_message(chat_id, f"📋 الإجابة:\n{answer}\n\nيمكنك تحديد النص ونسخه.")
    except Exception as exc:
        print("Callback error:", exc)
        answer_callback(query_id, "تعذر تنفيذ الطلب.")

@app.get("/")
def health():
    return jsonify({"status": "StudyCards AI is running"})

@app.post("/webhook")
def webhook():
    if WEBHOOK_SECRET:
        received_secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if not hmac.compare_digest(received_secret, WEBHOOK_SECRET):
            return jsonify({"error": "unauthorized"}), 401

    update = request.get_json(silent=True) or {}
    try:
        if "message" in update:
            handle_message(update["message"])
        elif "callback_query" in update:
            handle_callback(update["callback_query"])
    except Exception as exc:
        print("Update handling error:", exc)
    return jsonify({"ok": True})
