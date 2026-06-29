import os
import json
import uuid
import datetime
from threading import RLock
from typing import Dict, List, Any, Optional
from backend.config import settings

# Thread lock for local JSON database operations
_db_lock = RLock()

class DBService:
    def __init__(self):
        self.firebase_app = None
        self.db_reference = None
        self._initialize_db()

    def _initialize_db(self):
        """Initializes Firebase if configured, otherwise falls back to local JSON."""
        if settings.is_firebase_configured:
            try:
                import firebase_admin
                from firebase_admin import credentials
                from firebase_admin import db
                
                # Check if app is already initialized
                if not firebase_admin._apps:
                    cred_path = settings.firebase_credentials_path or "firebase-service-account.json"
                    cred = credentials.Certificate(cred_path)
                    self.firebase_app = firebase_admin.initialize_app(cred, {
                        'databaseURL': settings.firebase_database_url
                    })
                self.db_reference = db.reference()
                print("Firebase Realtime Database initialized successfully.")
                return
            except Exception as e:
                print(f"Error initializing Firebase, falling back to local database. Error: {e}")
        
        # Local JSON Fallback Initialization
        with _db_lock:
            if not os.path.exists(settings.local_db_path):
                self._save_local_db({
                    "tasks": {},
                    "calendar_events": [],
                    "agent_logs": [],
                    "users": {},
                    "google_tokens": {}
                })
                print(f"Created local JSON database at {settings.local_db_path}")

    def _read_local_db(self) -> Dict[str, Any]:
        """Reads local JSON database."""
        with _db_lock:
            if not os.path.exists(settings.local_db_path):
                return {"tasks": {}, "calendar_events": [], "agent_logs": [], "users": {}, "google_tokens": {}}
            try:
                with open(settings.local_db_path, "r") as f:
                    data = json.load(f)
                    # Backwards compatibility check
                    if "users" not in data:
                        data["users"] = {}
                    if "google_tokens" not in data:
                        data["google_tokens"] = {}
                    return data
            except Exception:
                return {"tasks": {}, "calendar_events": [], "agent_logs": [], "users": {}, "google_tokens": {}}

    def _save_local_db(self, data: Dict[str, Any]):
        """Writes to local JSON database."""
        with _db_lock:
            with open(settings.local_db_path, "w") as f:
                json.dump(data, f, indent=2)

    # USER MANAGEMENT
    def save_user(self, user: Dict[str, Any]) -> Dict[str, Any]:
        user_id = user.get("id") or str(uuid.uuid4())
        user["id"] = user_id
        if self.db_reference:
            try:
                self.db_reference.child("users").child(user_id).set(user)
                return user
            except Exception as e:
                print(f"Firebase error in save_user: {e}")
        
        data = self._read_local_db()
        data["users"][user_id] = user
        self._save_local_db(data)
        return user

    def get_user_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        if self.db_reference:
            try:
                users = self.db_reference.child("users").get()
                if users:
                    for u in users.values() if isinstance(users, dict) else users:
                        if u and u.get("email") == email:
                            return u
                return None
            except Exception as e:
                print(f"Firebase error in get_user_by_email: {e}")
        
        data = self._read_local_db()
        users = data.get("users", {})
        for u in users.values():
            if u.get("email") == email:
                return u
        return None

    def get_user(self, user_id: str) -> Optional[Dict[str, Any]]:
        if self.db_reference:
            try:
                return self.db_reference.child("users").child(user_id).get()
            except Exception as e:
                print(f"Firebase error in get_user: {e}")
        
        data = self._read_local_db()
        return data.get("users", {}).get(user_id)

    # GOOGLE TOKENS
    def save_google_token(self, user_id: str, token_data: Dict[str, Any]):
        if self.db_reference:
            try:
                self.db_reference.child("google_tokens").child(user_id).set(token_data)
                return
            except Exception as e:
                print(f"Firebase error in save_google_token: {e}")
        
        data = self._read_local_db()
        data["google_tokens"][user_id] = token_data
        self._save_local_db(data)

    def get_google_token(self, user_id: str) -> Optional[Dict[str, Any]]:
        if self.db_reference:
            try:
                return self.db_reference.child("google_tokens").child(user_id).get()
            except Exception as e:
                print(f"Firebase error in get_google_token: {e}")
        
        data = self._read_local_db()
        return data.get("google_tokens", {}).get(user_id)

    # TASKS CRUD
    def get_tasks(self, user_id: Optional[str] = None) -> List[Dict[str, Any]]:
        if self.db_reference:
            try:
                tasks_dict = self.db_reference.child("tasks").get()
                if not tasks_dict:
                    return []
                tasks = list(tasks_dict.values())
                if user_id:
                    tasks = [t for t in tasks if t.get("user_id") == user_id]
                return tasks
            except Exception as e:
                print(f"Firebase error in get_tasks: {e}")
        
        data = self._read_local_db()
        tasks = list(data.get("tasks", {}).values())
        if user_id:
            tasks = [t for t in tasks if t.get("user_id") == user_id]
        return tasks

    def get_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        if self.db_reference:
            try:
                return self.db_reference.child("tasks").child(task_id).get()
            except Exception as e:
                print(f"Firebase error in get_task: {e}")
        
        data = self._read_local_db()
        return data.get("tasks", {}).get(task_id)

    def save_task(self, task: Dict[str, Any]) -> Dict[str, Any]:
        task_id = task.get("id") or str(uuid.uuid4())
        task["id"] = task_id
        
        # Ensure timestamp fields exist
        now_str = datetime.datetime.now().isoformat()
        if "created_at" not in task:
            task["created_at"] = now_str
        if "last_touched" not in task:
            task["last_touched"] = now_str
            
        # Initialize default fields
        task.setdefault("subtasks", [])
        task.setdefault("status", "pending")
        task.setdefault("avoidance_score", 0)
        task.setdefault("is_contract_signed", False)
        task.setdefault("contract_text", "")
        task.setdefault("intervention_triggered", False)
        task.setdefault("emergency_mode_active", False)
        task.setdefault("emergency_plan", None)
        task.setdefault("autopsy_report", None)
        task.setdefault("user_id", None)
        
        if self.db_reference:
            try:
                self.db_reference.child("tasks").child(task_id).set(task)
                return task
            except Exception as e:
                print(f"Firebase error in save_task: {e}")

        # Local fallback
        data = self._read_local_db()
        data["tasks"][task_id] = task
        self._save_local_db(data)
        return task

    def update_task_field(self, task_id: str, fields: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Updates specific fields of a task."""
        if self.db_reference:
            try:
                self.db_reference.child("tasks").child(task_id).update(fields)
                return self.get_task(task_id)
            except Exception as e:
                print(f"Firebase error in update_task_field: {e}")
                
        data = self._read_local_db()
        if task_id in data["tasks"]:
            data["tasks"][task_id].update(fields)
            self._save_local_db(data)
            return data["tasks"][task_id]
        return None

    def delete_task(self, task_id: str) -> bool:
        if self.db_reference:
            try:
                self.db_reference.child("tasks").child(task_id).delete()
                return True
            except Exception as e:
                print(f"Firebase error in delete_task: {e}")
                
        data = self._read_local_db()
        if task_id in data["tasks"]:
            del data["tasks"][task_id]
            # Also clean up calendar events associated with this task
            data["calendar_events"] = [e for e in data.get("calendar_events", []) if e.get("task_id") != task_id]
            self._save_local_db(data)
            return True
        return False

    # CALENDAR EVENTS
    def get_calendar_events(self, user_id: Optional[str] = None) -> List[Dict[str, Any]]:
        if self.db_reference:
            try:
                events = self.db_reference.child("calendar_events").get()
                if not events:
                    return []
                if user_id:
                    events = [e for e in events if e.get("user_id") == user_id]
                return events
            except Exception as e:
                print(f"Firebase error in get_calendar_events: {e}")
                
        data = self._read_local_db()
        events = data.get("calendar_events", [])
        if user_id:
            events = [e for e in events if e.get("user_id") == user_id]
        return events

    def save_calendar_events(self, events: List[Dict[str, Any]], user_id: Optional[str] = None):
        # Merge new events with existing ones while tagging with user_id
        if user_id:
            for e in events:
                e["user_id"] = user_id

        if self.db_reference:
            try:
                # To prevent overwriting other users' events, we only set events belonging to this user
                # Fetch all first, remove this user's, append new ones, and set
                all_events = self.db_reference.child("calendar_events").get() or []
                if user_id:
                    all_events = [e for e in all_events if e.get("user_id") != user_id]
                else:
                    all_events = []
                all_events.extend(events)
                self.db_reference.child("calendar_events").set(all_events)
                return
            except Exception as e:
                print(f"Firebase error in save_calendar_events: {e}")
                
        data = self._read_local_db()
        if user_id:
            cleaned = [e for e in data.get("calendar_events", []) if e.get("user_id") != user_id]
        else:
            cleaned = []
        cleaned.extend(events)
        data["calendar_events"] = cleaned
        self._save_local_db(data)

    # AGENT LOGS / ACTIVITY FEED
    def get_agent_logs(self, user_id: Optional[str] = None, limit: int = 20) -> List[Dict[str, Any]]:
        if self.db_reference:
            try:
                logs = self.db_reference.child("agent_logs").get()
                if logs:
                    if isinstance(logs, list):
                        filtered_logs = [log for log in logs if log]
                    elif isinstance(logs, dict):
                        filtered_logs = list(logs.values())
                    else:
                        filtered_logs = []
                    
                    if user_id:
                        filtered_logs = [log for log in filtered_logs if log.get("user_id") == user_id]
                    return sorted(filtered_logs, key=lambda x: x.get("timestamp", ""), reverse=True)[:limit]
                return []
            except Exception as e:
                print(f"Firebase error in get_agent_logs: {e}")
                
        data = self._read_local_db()
        logs = data.get("agent_logs", [])
        if user_id:
            logs = [log for log in logs if log.get("user_id") == user_id]
        return sorted(logs, key=lambda x: x.get("timestamp", ""), reverse=True)[:limit]

    def add_agent_log(self, user_id: Optional[str], agent_name: str, message: str):
        log_entry = {
            "id": str(uuid.uuid4()),
            "user_id": user_id,
            "agent": agent_name,
            "message": message,
            "timestamp": datetime.datetime.now().isoformat()
        }
        
        if self.db_reference:
            try:
                self.db_reference.child("agent_logs").child(log_entry["id"]).set(log_entry)
                return
            except Exception as e:
                print(f"Firebase error in add_agent_log: {e}")
                
        data = self._read_local_db()
        if "agent_logs" not in data:
            data["agent_logs"] = []
        data["agent_logs"].append(log_entry)
        if len(data["agent_logs"]) > 500: # allow slightly larger cap for multi-user
            data["agent_logs"] = sorted(data["agent_logs"], key=lambda x: x.get("timestamp", ""))[-500:]
        self._save_local_db(data)

db_service = DBService()
