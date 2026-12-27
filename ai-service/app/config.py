from functools import cached_property
from pydantic_settings import BaseSettings
from pydantic import ConfigDict, Field


class Settings(BaseSettings):
    model_config = ConfigDict(env_file=".env", protected_namespaces=("settings_",))

    anthropic_api_key: str = ""
    llm_model: str = "claude-sonnet-4-6"
    llm_timeout_seconds: float = 30
    embedding_model: str = "all-MiniLM-L6-v2"

    # A complete connection string, when set, is used as given. Docker Compose passes one, and a
    # managed database that needs options such as sslmode=require is configured the same way.
    # Without it the URL is built from the DB_* parts below.
    database_url_env: str = Field(default="", validation_alias="DATABASE_URL")

    # The free public demo (see app/services/demo.py): example questions only, with answers
    # generated ahead of time by scripts/build_demo_answers.py. Empty path means the bundled file.
    demo_mode: bool = False
    demo_answers_path: str = ""

    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "homebase"
    db_user: str = "homebase"
    db_password: str = "homebase"

    @cached_property
    def database_url(self) -> str:
        if self.database_url_env:
            return self.database_url_env
        return f"postgresql://{self.db_user}:{self.db_password}@{self.db_host}:{self.db_port}/{self.db_name}"


settings = Settings()
