import sys
import os
import json
import datetime
from dateutil import parser

# Add current directory to path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from backend.services.db_service import db_service
from backend.services.calendar_service import calendar_service
from backend.services.gemini_service import gemini_service
from backend.main import app
from fastapi.testclient import TestClient

client = TestClient(app)

def run_tests():
    print("=================== STARTING CLUTCH BACKEND TEST SUITE ===================")
    
    # 1. Health check
    print("\n[TEST 1] Verifying Backend Health Check...")
    response = client.get("/api/health")
    assert response.status_code == 200, f"Health check failed: {response.text}"
    health_data = response.json()
    print(f"Health Status: {health_data}")
    print(f"Gemini Configured: {health_data['gemini_configured']}")
    print(f"Firebase Configured: {health_data['firebase_configured']}")
    
    # Clean database for testing
    if os.path.exists("backend/db.json"):
        try:
            os.remove("backend/db.json")
            print("Cleared existing test db.json")
        except Exception as e:
            print(f"Could not clear local db: {e}")
            
    # 2. Intake & Scheduling Agent Test
    print("\n[TEST 2] Verifying Intake Agent parsing & Planner scheduling...")
    task_input = "Submit college project by Sunday 11pm. Needs 4 hours of intense work."
    response = client.post("/api/tasks", json={"input_text": task_input})
    assert response.status_code == 200, f"Task creation failed: {response.text}"
    task = response.json()
    task_id = task["id"]
    
    print(f"Parsed Task Title: {task['title']}")
    print(f"Parsed Deadline: {task['deadline']}")
    print(f"Estimated Effort: {task['estimated_effort']} hours")
    print(f"Priority: {task['priority']}")
    print(f"Subtasks Generated: {len(task.get('subtasks', []))}")
    for idx, sub in enumerate(task.get('subtasks', [])):
        print(f"  - Subtask {idx+1}: {sub['title']} ({sub['estimated_effort']} hrs)")
        
    assert task["title"] != "", "Failed to extract title"
    assert len(task.get("subtasks", [])) > 0, "No subtasks generated"
    
    # 3. Calendar Work Blocks Schedule Verification
    print("\n[TEST 3] Verifying scheduled work blocks in calendar...")
    cal_response = client.get("/api/calendar")
    assert cal_response.status_code == 200, "Failed to retrieve calendar events"
    events = cal_response.json()
    
    work_blocks = [e for e in events if e.get("is_work_block") and e.get("task_id") == task_id]
    print(f"Total focus work blocks scheduled: {len(work_blocks)}")
    for block in work_blocks:
        print(f"  * Work Block: {block['summary']} [Start: {block['start']} -> End: {block['end']}]")
        
    assert len(work_blocks) > 0, "No work blocks scheduled"
    
    # 4. Procrastination & Avoidance Score Verification
    print("\n[TEST 4] Simulating procrastination to trigger Avoidance Detector...")
    # Shift last_touched 25 hours into the past
    sim_response = client.post(f"/api/tasks/{task_id}/simulate-avoidance", json={"hours": 25.0})
    assert sim_response.status_code == 200, "Simulation failed"
    
    # Now retrieve tasks to trigger dynamic avoidance score update & intervention check
    get_response = client.get("/api/tasks")
    assert get_response.status_code == 200
    tasks = get_response.json()
    
    updated_task = next(t for t in tasks if t["id"] == task_id)
    print(f"Simulated Avoidance Score: {updated_task['avoidance_score']}%")
    print(f"Intervention Triggered: {updated_task['intervention_triggered']}")
    
    # Since deadline is Sunday (~2-6 days from now) and last_touched was set 25h ago, 
    # the score should be > 0.
    assert updated_task["avoidance_score"] > 0, "Avoidance score remained 0"
    
    # If the deadline falls within 72 hours, intervention will trigger. Let's make sure negotiations are set or check structure.
    negotiations = updated_task.get("negotiation_options")
    if negotiations:
        print(f"Negotiation Options Fired:")
        for opt in negotiations:
            print(f"  [{opt['type'].upper()}]: {opt['description']} - {opt['details']}")
            
    # 5. Emergency Mode Verification
    print("\n[TEST 5] Activating Emergency Mode (2 hours left)...")
    em_response = client.post(f"/api/tasks/{task_id}/emergency")
    assert em_response.status_code == 200, "Failed to activate Emergency Mode"
    em_task = em_response.json()
    
    assert em_task["emergency_mode_active"] is True
    plan = em_task["emergency_plan"]
    print(f"Emergency Survival Plan:")
    for interval in plan["survival_plan"]:
        print(f"  [{interval['time_range']}]: {interval['task']}")
    print(f"Emergency Google Doc Template URL: {plan['doc_url']}")
    
    # 6. Task Completion & Autopsy Verification
    print("\n[TEST 6] Simulating Task Completion and Autopsy Generation...")
    comp_response = client.post(f"/api/tasks/{task_id}/complete")
    assert comp_response.status_code == 200, "Failed to complete task"
    completed_task = comp_response.json()
    
    assert completed_task["status"] == "completed"
    autopsy = completed_task.get("autopsy_report")
    assert autopsy is not None, "Autopsy report missing"
    print(f"Autopsy Status: {autopsy['status']}")
    print(f"Timeline Analysis: {autopsy['analysis']}")
    print(f"Behavioral Insight: {autopsy['behavioral_insight']}")
    
    # 7. Agent Feed Log verification
    print("\n[TEST 7] Fetching Agent Activity Feed Logs...")
    logs_response = client.get("/api/logs")
    assert logs_response.status_code == 200
    logs = logs_response.json()
    print(f"Recent Agent Activity Logs ({len(logs)} entries):")
    for log in logs[:8]:
        print(f"  [{log['timestamp']}] {log['agent']}: {log['message']}")
        
    print("\n=================== ALL BACKEND MODULES VERIFIED & PASSING! ===================")

if __name__ == "__main__":
    run_tests()
