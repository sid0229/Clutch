import datetime
import hashlib
import uuid
from dateutil import parser
from fastapi import FastAPI, HTTPException, Body, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from typing import Dict, Any, List, Optional
import pydantic

from backend.config import settings
from backend.services.db_service import db_service
from backend.services.calendar_service import calendar_service
from backend.services.docs_service import docs_service
from backend.services.gemini_service import gemini_service
from backend.services.google_auth_service import google_auth_service

app = FastAPI(title="Clutch Backend API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ==================== REQUEST MODELS ====================

class TaskCreate(pydantic.BaseModel):
    input_text: str

class TaskUpdate(pydantic.BaseModel):
    title: Optional[str] = None
    deadline: Optional[str] = None
    estimated_effort: Optional[float] = None
    priority: Optional[str] = None
    status: Optional[str] = None
    subtasks: Optional[List[Dict[str, Any]]] = None

class RegisterRequest(pydantic.BaseModel):
    name: str
    email: str
    password: str

class LoginRequest(pydantic.BaseModel):
    email: str
    password: str

# ==================== HELPER ====================

def _hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()

def get_user_id(x_user_id: Optional[str] = Header(default=None)) -> Optional[str]:
    return x_user_id

# ==================== HEALTH ====================

@app.get("/api/health")
def health_check():
    return {
        "status": "healthy",
        "gemini_configured": settings.is_gemini_configured,
        "firebase_configured": settings.is_firebase_configured,
        "local_db_path": settings.local_db_path
    }

# ==================== USER AUTH ====================

@app.post("/api/auth/register")
def register(payload: RegisterRequest):
    """Register a new user account."""
    existing = db_service.get_user_by_email(payload.email)
    if existing:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    user = {
        "id": str(uuid.uuid4()),
        "name": payload.name,
        "email": payload.email,
        "password_hash": _hash_password(payload.password),
        "created_at": datetime.datetime.now().isoformat()
    }
    saved = db_service.save_user(user)
    db_service.add_agent_log(saved["id"], "Intake Agent", f"Welcome to Clutch, {saved['name']}! Account created.")
    return {"id": saved["id"], "name": saved["name"], "email": saved["email"]}

@app.post("/api/auth/login")
def login(payload: LoginRequest):
    """Login with email and password."""
    user = db_service.get_user_by_email(payload.email)
    if not user or user.get("password_hash") != _hash_password(payload.password):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    return {"id": user["id"], "name": user["name"], "email": user["email"]}

# ==================== TASKS ROUTE ====================

@app.get("/api/tasks")
def get_tasks(x_user_id: Optional[str] = Header(default=None)):
    user_id = x_user_id
    tasks = db_service.get_tasks(user_id)
    now = datetime.datetime.now()
    updated_tasks = []

    for task in tasks:
        if task.get("status") in ["completed", "missed"]:
            task["avoidance_score"] = 0
            updated_tasks.append(task)
            continue
        try:
            deadline = parser.isoparse(task["deadline"])
            last_touched = parser.isoparse(task["last_touched"])
            total_duration = (deadline - last_touched).total_seconds()
            elapsed_untouched = (now - last_touched).total_seconds()

            if total_duration <= 0 or now >= deadline:
                task["avoidance_score"] = 100
            else:
                task["avoidance_score"] = min(100, max(0, int((elapsed_untouched / total_duration) * 100)))

            hours_untouched = elapsed_untouched / 3600
            hours_remaining = (deadline - now).total_seconds() / 3600

            if hours_remaining <= 72 and hours_untouched >= 24 and not task.get("intervention_triggered"):
                options = gemini_service.run_avoidance_agent(task, hours_untouched, hours_remaining, user_id)
                task["intervention_triggered"] = True
                task["negotiation_options"] = options
                db_service.add_agent_log(
                    user_id, "Avoidance Detector Agent",
                    f"⚠️ Intervened on '{task['title']}' (untouched {hours_untouched:.1f}h). Generated scope negotiation."
                )
            db_service.save_task(task)
        except Exception as e:
            print(f"Error computing avoidance score for task {task.get('id')}: {e}")
        updated_tasks.append(task)

    return updated_tasks

@app.post("/api/tasks")
def create_task(payload: TaskCreate, x_user_id: Optional[str] = Header(default=None)):
    user_id = x_user_id
    task_metadata = gemini_service.run_intake_agent(payload.input_text, user_id)
    task_metadata["user_id"] = user_id
    task = db_service.save_task(task_metadata)

    subtasks = gemini_service.run_planner_agent(task, user_id)
    task["subtasks"] = subtasks
    task = db_service.save_task(task)

    calendar_service.schedule_work_blocks(
        task_id=task["id"],
        title=task["title"],
        deadline_str=task["deadline"],
        effort_hours=task["estimated_effort"],
        user_id=user_id
    )

    contract_text = (
        f"I commit to completing '{task['title']}' "
        f"by {parser.isoparse(task['deadline']).strftime('%A, %b %d at %I:%M %p')}. "
        f"I have allocated {task['estimated_effort']} hours of focus time. "
        f"If I fail, Clutch will run a behavioral autopsy."
    )
    task["contract_text"] = contract_text
    db_service.save_task(task)
    return task

@app.post("/api/tasks/{task_id}/touch")
def touch_task(task_id: str, x_user_id: Optional[str] = Header(default=None)):
    task = db_service.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    fields = {
        "last_touched": datetime.datetime.now().isoformat(),
        "avoidance_score": 0,
        "intervention_triggered": False,
        "negotiation_options": None
    }
    updated = db_service.update_task_field(task_id, fields)
    db_service.add_agent_log(x_user_id, "Avoidance Detector Agent", f"Task '{task['title']}' touched. Avoidance reset to 0%.")
    return updated

@app.post("/api/tasks/{task_id}/simulate-avoidance")
def simulate_avoidance(task_id: str, hours: float = Body(25.0, embed=True), x_user_id: Optional[str] = Header(default=None)):
    task = db_service.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    past_time = datetime.datetime.now() - datetime.timedelta(hours=hours)
    updated = db_service.update_task_field(task_id, {"last_touched": past_time.isoformat()})
    db_service.add_agent_log(
        x_user_id, "System Monitor",
        f"Simulated procrastination. Pushed back last_touched for '{task['title']}' by {hours} hours."
    )
    return updated

@app.post("/api/tasks/{task_id}/sign")
def sign_contract(task_id: str, x_user_id: Optional[str] = Header(default=None)):
    task = db_service.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    updated = db_service.update_task_field(task_id, {"is_contract_signed": True})
    db_service.add_agent_log(x_user_id, "Intake Agent", f"Commitment contract signed for '{task['title']}'!")
    return updated

@app.post("/api/tasks/{task_id}/negotiate")
def negotiate_task(task_id: str, choice: Dict[str, Any] = Body(...), x_user_id: Optional[str] = Header(default=None)):
    task = db_service.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    option_type = choice.get("type")
    details = choice.get("details", "")

    if option_type == "cut_scope":
        new_effort = max(1.0, round(task.get("estimated_effort", 3.0) * 0.5, 1))
        fields = {
            "estimated_effort": new_effort,
            "details": task.get("details", "") + f"\n[Scope Cut: {details}]",
            "intervention_triggered": False,
            "negotiation_options": None,
            "last_touched": datetime.datetime.now().isoformat()
        }
        db_service.update_task_field(task_id, fields)
        calendar_service.schedule_work_blocks(task_id, task["title"], task["deadline"], new_effort, x_user_id)
        db_service.add_agent_log(x_user_id, "Planner Agent", f"Negotiated: Cut scope of '{task['title']}'. Work blocks shortened.")

    elif option_type == "reschedule":
        events = db_service.get_calendar_events(x_user_id)
        rescheduled_events = []
        for e in events:
            if not e.get("is_work_block") and e.get("summary") not in ["Sleep", "Dinner & Wind-down"]:
                e["summary"] = f"[RESCHEDULED] {e['summary']}"
            rescheduled_events.append(e)
        db_service.save_calendar_events(rescheduled_events, x_user_id)
        db_service.update_task_field(task_id, {
            "intervention_triggered": False,
            "negotiation_options": None,
            "last_touched": datetime.datetime.now().isoformat()
        })
        db_service.add_agent_log(x_user_id, "Planner Agent", f"Negotiated: Rescheduled non-essential events to accommodate '{task['title']}'.")

    elif option_type == "emergency":
        return trigger_emergency_mode(task_id, x_user_id=x_user_id)

    return db_service.get_task(task_id)

@app.delete("/api/tasks/{task_id}")
def delete_task(task_id: str):
    success = db_service.delete_task(task_id)
    if not success:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"success": True}

@app.put("/api/tasks/{task_id}")
def update_task(task_id: str, payload: TaskUpdate):
    task = db_service.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    fields = payload.dict(exclude_unset=True)
    fields["last_touched"] = datetime.datetime.now().isoformat()
    updated = db_service.update_task_field(task_id, fields)
    return updated

# ==================== CALENDAR ROUTE ====================

@app.get("/api/calendar")
def get_calendar(x_user_id: Optional[str] = Header(default=None)):
    return calendar_service.get_events(x_user_id)

@app.post("/api/calendar/clear-work-blocks")
def clear_work_blocks(x_user_id: Optional[str] = Header(default=None)):
    events = calendar_service.get_events(x_user_id)
    cleaned = [e for e in events if not e.get("is_work_block")]
    db_service.save_calendar_events(cleaned, x_user_id)
    db_service.add_agent_log(x_user_id, "Planner Agent", "Cleared all Clutch Focus work blocks from calendar.")
    return cleaned

# ==================== EMERGENCY MODE ROUTE ====================

@app.post("/api/tasks/{task_id}/emergency")
def trigger_emergency_mode(task_id: str, x_user_id: Optional[str] = Header(default=None)):
    task = db_service.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    emergency_payload = gemini_service.run_emergency_agent(task, x_user_id)
    doc_meta = docs_service.create_survival_doc(task["title"], emergency_payload["doc_template"], x_user_id)

    fields = {
        "emergency_mode_active": True,
        "emergency_plan": {
            "survival_plan": emergency_payload["survival_plan"],
            "doc_url": doc_meta["url"],
            "doc_draft": doc_meta["draft_preview"]
        },
        "last_touched": datetime.datetime.now().isoformat()
    }
    updated = db_service.update_task_field(task_id, fields)
    db_service.add_agent_log(x_user_id, "Emergency Mode Agent", f"🚨 Emergency Takeover active for '{task['title']}'!")
    return updated

# ==================== AUTOPSY ROUTE ====================

@app.post("/api/tasks/{task_id}/complete")
def complete_task(task_id: str, x_user_id: Optional[str] = Header(default=None)):
    task = db_service.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    db_service.update_task_field(task_id, {"status": "completed", "last_touched": datetime.datetime.now().isoformat()})
    updated_task = db_service.get_task(task_id)
    autopsy = gemini_service.run_autopsy_agent(updated_task, x_user_id)
    db_service.update_task_field(task_id, {"autopsy_report": autopsy})
    db_service.add_agent_log(
        x_user_id, "Autopsy Agent",
        f"Completed post-deadline autopsy for '{task['title']}'. Insight: {autopsy.get('behavioral_insight')}"
    )
    return db_service.get_task(task_id)

@app.post("/api/tasks/{task_id}/miss")
def miss_task(task_id: str, x_user_id: Optional[str] = Header(default=None)):
    task = db_service.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    db_service.update_task_field(task_id, {"status": "missed", "last_touched": datetime.datetime.now().isoformat()})
    updated_task = db_service.get_task(task_id)
    autopsy = gemini_service.run_autopsy_agent(updated_task, x_user_id)
    db_service.update_task_field(task_id, {"autopsy_report": autopsy})
    db_service.add_agent_log(
        x_user_id, "Autopsy Agent",
        f"Completed post-deadline autopsy for '{task['title']}' (MISSED). Insight: {autopsy.get('behavioral_insight')}"
    )
    return db_service.get_task(task_id)

# ==================== AGENT LOGS ====================

@app.get("/api/logs")
def get_logs(x_user_id: Optional[str] = Header(default=None), limit: int = 20):
    return db_service.get_agent_logs(x_user_id, limit)

# ==================== GOOGLE AUTHENTICATION ====================

@app.get("/api/auth/google/url")
def get_google_auth_url(x_user_id: Optional[str] = Header(default=None)):
    """Generates the Google OAuth authorization URL for the current user."""
    if not x_user_id:
        raise HTTPException(status_code=401, detail="x-user-id header required")
    try:
        url = google_auth_service.get_authorization_url(x_user_id)
        return {"url": url}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/auth/google/callback")
def google_auth_callback(code: str, state: Optional[str] = None):
    """Receives the OAuth code, saves user's token, and redirects back to frontend."""
    user_id = state  # user_id was passed as 'state'
    if not user_id:
        return RedirectResponse(url=f"{settings.frontend_url}?auth=error&reason=missing_user")
    try:
        google_auth_service.fetch_token_from_code(code, user_id)
        return RedirectResponse(url=f"{settings.frontend_url}?auth=success")
    except Exception as e:
        print(f"OAuth Callback Error: {e}")
        return RedirectResponse(url=f"{settings.frontend_url}?auth=error")

@app.get("/api/auth/google/status")
def google_auth_status(x_user_id: Optional[str] = Header(default=None)):
    """Checks if the current user has valid Google credentials."""
    if not x_user_id:
        return {"authenticated": False}
    return {"authenticated": google_auth_service.is_authenticated(x_user_id)}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=settings.host, port=settings.port)
