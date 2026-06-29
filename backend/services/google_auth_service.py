import os
import json
from typing import Optional
from google_auth_oauthlib.flow import Flow
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from backend.config import settings

# OAuth Scopes we need
SCOPES = [
    "https://www.googleapis.com/auth/calendar",
    "https://www.googleapis.com/auth/documents",
    "https://www.googleapis.com/auth/drive.file"
]

class GoogleAuthService:
    def __init__(self):
        self.scopes = SCOPES

    def get_client_config(self) -> dict:
        return {
            "web": {
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
                "redirect_uris": [f"{settings.backend_url.rstrip('/')}/api/auth/google/callback"]
            }
        }

    def get_authorization_url(self, user_id: str) -> str:
        client_config = self.get_client_config()
        flow = Flow.from_client_config(
            client_config,
            scopes=self.scopes,
            redirect_uri=f"{settings.backend_url}/api/auth/google/callback"
        )
        auth_url, _ = flow.authorization_url(
            access_type='offline',
            include_granted_scopes='true',
            prompt='consent',
            state=user_id  # pass user_id as state so callback knows who to save to
        )
        return auth_url

    def fetch_token_from_code(self, code: str, user_id: str):
        from backend.services.db_service import db_service
        client_config = self.get_client_config()
        flow = Flow.from_client_config(
            client_config,
            scopes=self.scopes,
            redirect_uri=f"{settings.backend_url}/api/auth/google/callback"
        )
        flow.fetch_token(code=code)
        credentials = flow.credentials
        self._save_credentials(user_id, credentials)
        return credentials

    def _save_credentials(self, user_id: str, credentials: Credentials):
        from backend.services.db_service import db_service
        token_data = {
            "token": credentials.token,
            "refresh_token": credentials.refresh_token,
            "token_uri": credentials.token_uri,
            "client_id": credentials.client_id,
            "client_secret": credentials.client_secret,
            "scopes": list(credentials.scopes) if credentials.scopes else list(self.scopes)
        }
        db_service.save_google_token(user_id, token_data)
        print(f"Google credentials saved for user {user_id}")

    def load_credentials(self, user_id: str) -> Optional[Credentials]:
        from backend.services.db_service import db_service
        token_data = db_service.get_google_token(user_id)
        if not token_data:
            return None
        try:
            creds = Credentials(
                token=token_data.get("token"),
                refresh_token=token_data.get("refresh_token"),
                token_uri=token_data.get("token_uri", "https://oauth2.googleapis.com/token"),
                client_id=token_data.get("client_id"),
                client_secret=token_data.get("client_secret"),
                scopes=token_data.get("scopes", self.scopes)
            )
            if creds and creds.expired and creds.refresh_token:
                try:
                    creds.refresh(Request())
                    self._save_credentials(user_id, creds)
                except Exception as e:
                    print(f"Error refreshing token for user {user_id}: {e}")
                    return None
            return creds
        except Exception as e:
            print(f"Error loading credentials for user {user_id}: {e}")
            return None

    def is_authenticated(self, user_id: str) -> bool:
        creds = self.load_credentials(user_id)
        return creds is not None and creds.valid

    def get_calendar_service(self, user_id: str):
        creds = self.load_credentials(user_id)
        if not creds:
            raise Exception(f"Google credentials not found for user {user_id}.")
        return build("calendar", "v3", credentials=creds)

    def get_docs_service(self, user_id: str):
        creds = self.load_credentials(user_id)
        if not creds:
            raise Exception(f"Google credentials not found for user {user_id}.")
        return build("docs", "v1", credentials=creds)

    def get_drive_service(self, user_id: str):
        creds = self.load_credentials(user_id)
        if not creds:
            raise Exception(f"Google credentials not found for user {user_id}.")
        return build("drive", "v3", credentials=creds)

google_auth_service = GoogleAuthService()
