"""Generate study flashcards with the Gemini API."""
import json
import re
from google import genai
from google.genai import types
from config import GEMINI_API_KEYS, GEMINI_MODELS


def _extract_json(text):
    """Extract a JSON array even if the model wraps it in Markdown fences."""
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.I)
    start, end = cleaned.find("["), cleaned.rfind("]")
    if start == -1 or end == -1:
        raise ValueError("Gemini did not return a JSON array.")
    return json.loads(cleaned[start:end + 1])


def generate_flashcards(
    lecture_text=None, count=5, file_bytes=None, mime_type=None, caption=None
):
    if not GEMINI_API_KEYS:
        raise RuntimeError("لم تتم إضافة GEMINI_API_KEYS في إعدادات البيئة.")

    base_instruction = (
        f"أنت مساعد تعليمي. أنشئ {count} بطاقة مراجعة باللغة العربية اعتماداً حصراً "
        "على محتوى المحاضرة المرفق (نص أو صورة أو ملف). لا تضف معلومات من خارج المحتوى.\n"
        "اجعل كل بطاقة سؤالاً واضحاً وإجابة دقيقة ومختصرة.\n"
        "أعد النتيجة بصيغة JSON صحيحة فقط، وهي مصفوفة من عناصر بالشكل:\n"
        '[{"question": "السؤال", "answer": "الإجابة"}]'
    )

    contents = [base_instruction]
    if caption:
        contents.append(f"ملاحظة المستخدم:\n{caption}")
    if lecture_text:
        contents.append(f"نص المحاضرة:\n{lecture_text}")
    if file_bytes and mime_type:
        contents.append(types.Part.from_bytes(data=file_bytes, mime_type=mime_type))

    last_error = None
    for api_key in GEMINI_API_KEYS:
        client = genai.Client(api_key=api_key)
        for model in GEMINI_MODELS:
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=contents,
                )
                cards = _extract_json(response.text or "")
                valid_cards = [
                    {
                        "question": str(card["question"]).strip(),
                        "answer": str(card["answer"]).strip(),
                    }
                    for card in cards
                    if isinstance(card, dict) and card.get("question") and card.get("answer")
                ]
                if not valid_cards:
                    raise ValueError("لم يُرجع Gemini بطاقات صالحة.")
                return valid_cards[:count]
            except Exception as exc:
                last_error = exc
    raise RuntimeError(f"تعذر توليد البطاقات: {last_error}")
