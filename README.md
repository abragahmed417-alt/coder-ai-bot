# StudyCards AI Telegram Bot

بوت تيليجرام تجريبي يحوّل نص المحاضرة إلى بطاقات سؤال وجواب باستخدام Gemini.

## الملفات
- `app.py`: نقطة تشغيل Flask وتسجيل Webhook.
- `main.py`: استقبال تحديثات Telegram وإدارة المحادثة.
- `config.py`: قراءة الإعدادات من متغيرات البيئة.
- `gemini_service.py`: إرسال نص المحاضرة إلى Gemini.
- `telegram_service.py`: دوال الاتصال بواجهة Telegram Bot API.
- `requirements.txt`: مكتبات المشروع.

## التشغيل المحلي
1. أنشئ بيئة افتراضية: `python -m venv venv`
2. فعّلها.
3. ثبّت المكتبات: `pip install -r requirements.txt`
4. انسخ `.env.example` إلى ملف اسمه `.env` وأدخل القيم السرية.
5. شغّل: `python -m flask --app app run`

## إعداد Render
- Build Command: `pip install -r requirements.txt`
- Start Command: `gunicorn app:app`

أضف المتغيرات الموجودة في `.env.example` إلى Environment Variables في Render.
`RENDER_EXTERNAL_URL` يوفره Render تلقائياً في Web Service، ويمكن إضافته يدوياً إذا لم يظهر.

## تنبيه
هذا إصدار تعليمي أولي. تخزين جلسات المستخدمين في الذاكرة مؤقت، وقد تُفقد عند إعادة تشغيل الخدمة. لا ترفع ملف `.env` أو أي مفاتيح سرية إلى GitHub.
