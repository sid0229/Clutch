from typing import Dict, Any, Optional
from backend.services.db_service import db_service
from backend.services.google_auth_service import google_auth_service

class DocsService:
    def create_survival_doc(self, task_title: str, doc_content: str,
                            user_id: Optional[str] = None) -> Dict[str, str]:
        """
        Creates a Google Doc with an emergency survival template.
        If the user has linked Google, creates a real Doc; otherwise returns a mock URL.
        """
        doc_title = f"Clutch Emergency Template: {task_title}"
        doc_url = None  # Will be set to real URL only when Google Docs creates it
        is_live = False

        if user_id and google_auth_service.is_authenticated(user_id):
            try:
                docs_api = google_auth_service.get_docs_service(user_id)
                doc = docs_api.documents().create(body={"title": doc_title}).execute()
                doc_id = doc.get("documentId")

                requests = [{
                    'insertText': {
                        'location': {'index': 1},
                        'text': doc_content
                    }
                }]
                docs_api.documents().batchUpdate(
                    documentId=doc_id, body={"requests": requests}
                ).execute()

                doc_url = f"https://docs.google.com/document/d/{doc_id}/edit"
                is_live = True
            except Exception as e:
                print(f"Error creating real Google Doc for user {user_id}: {e}")

        db_service.add_agent_log(
            user_id, "Emergency Mode Agent",
            f"Created project template Document for '{task_title}' to eliminate blank-page paralysis."
        )

        return {
            "title": doc_title,
            "url": doc_url,
            "is_live": is_live,
            "draft_preview": doc_content
        }

docs_service = DocsService()
