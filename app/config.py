import os
from dotenv import load_dotenv

load_dotenv()


class Settings:
    PROJECT_NAME: str = "Учебный форум"
    PROJECT_VERSION: str = "1.0.0"

    # База данных SQLite (для разработки)
    DATABASE_URL: str = "sqlite:///./forum.db"

    # JWT
    SECRET_KEY: str = os.getenv("SECRET_KEY", "your-secret-key-here-change-in-production")
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30

    # Yandex Cloud (пока оставляем пустым)
    YANDEX_CLOUD_ACCESS_KEY: str = os.getenv("YANDEX_CLOUD_ACCESS_KEY", "")
    YANDEX_CLOUD_SECRET_KEY: str = os.getenv("YANDEX_CLOUD_SECRET_KEY", "")
    YANDEX_CLOUD_BUCKET: str = os.getenv("YANDEX_CLOUD_BUCKET", "forum-app")


settings = Settings()