from app.config import Settings


def test_empty_values_fall_back_to_defaults(monkeypatch):
    # .env.example leaves keys for later phases blank; that must not break startup.
    monkeypatch.setenv("EMBED_DIMENSIONS", "")
    monkeypatch.setenv("CHAT_MODEL", "")
    settings = Settings()
    assert settings.embed_dimensions is None
    assert settings.chat_model == ""


def test_database_url_built_from_parts(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    settings = Settings(postgres_user="u", postgres_password="p", postgres_host="h", postgres_db="d")
    assert settings.database_url == "postgresql+psycopg://u:p@h:5432/d"


def test_model_config_per_role(monkeypatch):
    monkeypatch.setenv("CHAT_PROVIDER", "openrouter")
    monkeypatch.setenv("CHAT_MODEL", "some/model")
    chat = Settings().model_for("chat")
    assert chat.provider == "openrouter" and chat.model == "some/model"
