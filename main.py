"""Flask webhook endpoint and Telegram conversation logic."""
import hmac
import threading
from flask import Flask, request, jsonify
import requests

from config import (
    TELEGRAM_BOT_TOKEN,
    WEBHOOK_SECRET,
    RENDER_EXTERNAL_URL,
)
from gemini_service import generate_flashcards
from telegram_service import (
    send_message,
    answer_callback,
    edit_message,
    download_file,
)

app = Flask(__name__)

# Simple in-memory storage. Cleared if Render restarts.
user_sessions = {}

SUPPORTED_MIME_TYPES = {
    "application/pdf",
    "image/jpeg",
    "image/png",
    "image/webp",
    "text/plain",
}
MAX_FILE_SIZE_BYTES = 18 * 1024 * 1024  # 18 MB (Telegram Bot API limit is 20 MB)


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
    caption = (message.get("caption") or "").strip()

    if text == "/start":
        user_sessions[chat_id] = {"stage": "lecture"}
        send_message(
            chat_id,
            "مرحباً بك في StudyCards AI 🎓\n\n"
            "أرسل لي:\n"
            "• نص المحاضرة\n"
            "• أو صورة (سبورة / شريحة)\n"
            "• أو ملف PDF أو TXT\n\n"
            "وسأحوّلها إلى بطاقات سؤال وجواب للمراجعة."
        )
        return

    if text == "/help":
        send_message(
            chat_id,
            "أرسل /start للبدء، ثم أرسل نص المحاضرة أو صورة أو ملف PDF/TXT، وبعدها حدد عدد البطاقات."
        )
        return

    # 1) إذا أرسل المستخدم صورة
    if message.get("photo"):
        largest_photo = message["photo"][-1]
        user_sessions[chat_id] = {
            "stage": "count",
            "input_type": "file",
            "file_id": largest_photo["file_id"],
            "mime_type": "image/jpeg",
            "caption": caption,
        }
        send_message(chat_id, "📸 تم استلام الصورة! كم بطاقة تريد؟ أرسل رقماً من 1 إلى 20.")
        return

    # 2) إذا أرسل المستخدم ملفاً (PDF / صورة كملف / TXT)
    if message.get("document"):
        doc = message["document"]
        mime_type = (doc.get("mime_type") or "").lower()
        file_name = (doc.get("file_name") or "").lower()
        file_size = doc.get("file_size") or 0

        if not mime_type and file_name.endswith(".pdf"):
            mime_type = "application/pdf"
        elif file_name.endswith((".txt", ".md")):
            mime_type = "text/plain"

        if mime_type not in SUPPORTED_MIME_TYPES:
            send_message(
                chat_id,
                "صيغة الملف غير مدعومة حالياً.\nأرسل ملف PDF أو صورة (JPG/PNG/WEBP) أو ملف TXT."
            )
            return

        if file_size > MAX_FILE_SIZE_BYTES:
            send_message(chat_id, "حجم الملف كبير جداً (الحد الأقصى 18 ميجابايت).")
            return

        user_sessions[chat_id] = {
            "stage": "count",
            "input_type": "file",
            "file_id": doc["file_id"],
            "mime_type": mime_type,
            "caption": caption,
        }
        send_message(chat_id, "📄 تم استلام الملف! كم بطاقة تريد؟ أرسل رقماً من 1 إلى 20.")
        return

    if not text:
        send_message(chat_id, "أرسل نص المحاضرة أو صورة أو ملف PDF/TXT حتى أستطيع إنشاء البطاقات.")
        return

    session = user_sessions.setdefault(chat_id, {"stage": "lecture"})

    # 3) استقبال عدد البطاقات وتوليدها
    if session.get("stage") == "count":
        try:
            count = int(text)
            if not 1 <= count <= 20:
                raise ValueError
        except ValueError:
            send_message(chat_id, "من فضلك أرسل رقماً من 1 إلى 20.")
            return

        send_message(chat_id, "⏳ أعمل الآن على قراءة المحتوى وإعداد بطاقات المراجعة...")
        try:
            if session.get("input_type") == "file":
                file_bytes = download_file(session["file_id"])
                mime_type = session["mime_type"]
                if mime_type == "text/plain":
                    lecture_text = file_bytes.decode("utf-8", errors="ignore")
                    cards = generate_flashcards(
                        lecture_text=lecture_text,
                        count=count,
                        caption=session.get("caption"),
                    )
                else:
                    cards = generate_flashcards(
                        count=count,
                        file_bytes=file_bytes,
                        mime_type=mime_type,
                        caption=session.get("caption"),
                    )
            else:
                cards = generate_flashcards(lecture_text=session["lecture"], count=count)

            user_sessions[chat_id] = {"stage": "cards", "cards": cards}
            send_message(chat_id, f"تم إنشاء {len(cards)} بطاقة بنجاح! لنبدأ المراجعة 👇")
            _show_card(chat_id, None, cards, 0)
        except Exception as exc:
            print("Flashcard generation error:", exc)
            user_sessions[chat_id] = {"stage": "lecture"}
            send_message(
                chat_id,
                "حدث خطأ أثناء قراءة المحتوى أو إنشاء البطاقات. حاول مجدداً بإرسال /start."
            )
        return

    # 4) استقبال نص محاضرة عادي
    user_sessions[chat_id] = {
        "stage": "count",
        "input_type": "text",
        "lecture": text,
    }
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


def _process_update(update):
    try:
        if "message" in update:
            handle_message(update["message"])
        elif "callback_query" in update:
            handle_callback(update["callback_query"])
    except Exception as exc:
        print("Update handling error:", exc)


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
    # الرد فوراً على تيليجرام وتشغيل المعالجة في الخلفية لمنع إعادة الإرسال
    threading.Thread(target=_process_update, args=(update,), daemon=True).start()
    return jsonify({"ok": True})
