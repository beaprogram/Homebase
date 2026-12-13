from app.config import Settings


def test_database_url_is_used_as_given(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db.example.com/homebase?sslmode=require")
    monkeypatch.setenv("DB_HOST", "ignored-host")
    assert Settings(_env_file=None).database_url == "postgresql://u:p@db.example.com/homebase?sslmode=require"


def test_database_url_is_built_from_parts_without_it(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("DB_HOST", "postgres")
    monkeypatch.setenv("DB_PASSWORD", "secret")
    assert Settings(_env_file=None).database_url == "postgresql://homebase:secret@postgres:5432/homebase"
