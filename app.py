from main import app, set_webhook

# Register Telegram webhook when Render loads the application.
# Render provides RENDER_EXTERNAL_URL automatically.
webhook_registered = set_webhook()

if webhook_registered:
    print("Telegram webhook registered successfully.")
else:
    print("Telegram webhook registration was not confirmed.")
