import os
from pydantic_settings import BaseSettings
from typing import Optional

class Settings(BaseSettings):
    # App Settings
    app_name: str = "Clutch Backend"
    host: str = "0.0.0.0"
    port: int = 8000
    
    # API Keys & Credentials
    gemini_api_key: Optional[str] = None
    firebase_database_url: Optional[str] = None
    firebase_credentials_path: Optional[str] = None
    
    # OAuth configuration (Google Calendar & Docs)
    google_client_id: Optional[str] = None
    google_client_secret: Optional[str] = None

    # App URLs (for OAuth redirects)
    backend_url: str = "http://localhost:8000"
    frontend_url: str = "http://localhost:3000"
    
    # Storage directory for local JSON fallback database
    local_db_path: str = os.path.join(os.path.dirname(os.path.abspath(__file__)), "db.json")
    
    @property
    def is_gemini_configured(self) -> bool:
        return bool(self.gemini_api_key)
        
    @property
    def is_firebase_configured(self) -> bool:
        return bool(self.firebase_database_url) and (
            bool(self.firebase_credentials_path) or os.path.exists("firebase-service-account.json")
        )

    class Config:
        env_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")

settings = Settings()
