from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime config, read from environment variables or a local .env file.

    Database URLs live in db.settings, since ingest/ needs them too.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    anthropic_api_key: SecretStr | None = None
    # The OAuth client id from Google Cloud Console. Not a secret (it's in the web page too).
    google_client_id: str = ""
    # Sites allowed to call the API from a browser, comma-separated (the deployed website). Empty in
    # development, where the web dev server forwards /api so the browser sees one site.
    allowed_origins: str = ""
    session_days: int = 30

    @property
    def allowed_origin_list(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]


settings = Settings()
