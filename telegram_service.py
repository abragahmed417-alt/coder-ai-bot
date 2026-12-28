"""Small helper functions for Telegram Bot API requests."""
import requests
from config import TELEGRAM_BOT_TOKEN


def telegram_request(method, payload=None):
    if not TELEGRAM_BOT_TOKEN:
        raise RuntimeError("لم تتم إضافة TELEGRAM_BOT_TOKEN.")
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/{method}"
    response = requests.post(
        url,
        json=payload or {},
        timeout=30,
    )
    response.raise_for_status()
    result = response.json()
    if not result.get("ok"):
        raise RuntimeError(result.get("description", "Telegram API error"))
    return result.get("result")


def download_file(file_id):
    """Download a file or photo from Telegram servers as bytes."""
    file_info = telegram_request("getFile", {"file_id": file_id})
    file_path = file_info.get("file_path")
    if not file_path:
        raise RuntimeError("لم يتم العثور على مسار الملف في تيليجرام.")
    url = f"https://api.telegram.org/file/bot{TELEGRAM_BOT_TOKEN}/{file_path}"
    response = requests.get(url, timeout=60)
    response.raise_for_status()
    return response.content


def send_message(chat_id, text, reply_markup=None):
    payload = {"chat_id": chat_id, "text": text}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    return telegram_request("sendMessage", payload)


def answer_callback(callback_query_id, text=""):
    return telegram_request(
        "answerCallbackQuery",
        {"callback_query_id": callback_query_id, "text": text},
    )


def edit_message(chat_id, message_id, text, reply_markup=None):
    payload = {"chat_id": chat_id, "message_id": message_id, "text": text}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    return telegram_request("editMessageText", payload)
