from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Groq / LangChain
    groq_api_key: str = ""
    langchain_model: str = "llama-3.1-8b-instant"

    # Deepgram STT
    deepgram_api_key: str = ""

    # Cartesia TTS
    cartesia_api_key: str = ""
    cartesia_voice_id: str = ""

    # Google Calendar
    google_credentials_path: str = "credentials/credentials.json"
    google_token_path: str = "credentials/token.json"

    # App
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    user_timezone: str = "America/New_York"

    # LangSmith (optional tracing)
    langchain_tracing_v2: bool = False
    langchain_api_key: str = ""
    langchain_project: str = "voice-agent"

    # Feature flags
    calendar_enabled: bool = False

    # Task tracker path (relative to project root)
    agent_tasks_path: str = "AGENT_TASKS.md"


settings = Settings()
