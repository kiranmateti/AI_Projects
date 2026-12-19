import os

# Test settings, set before the app is imported. No real keys or services are used.
os.environ.update(
    {
        "WHATSAPP_VERIFY_TOKEN": "test-verify-token",
        "WHATSAPP_APP_SECRET": "test-app-secret",
        "WHATSAPP_ACCESS_TOKEN": "test-access-token",
        "WHATSAPP_PHONE_NUMBER_ID": "111",
        "DATABASE_URL": "postgresql+psycopg://test:test@localhost:5432/test",
        "REDIS_URL": "redis://localhost:6379/0",
    }
)
