import json
import datetime
import re
from typing import Dict, Any, List, Optional
from backend.config import settings
from backend.services.db_service import db_service

class GeminiService:
    def __init__(self):
        self.model_name = "gemini-2.5-flash"
        self._client = None
        self._init_client()

    def _init_client(self):
        """Initializes the Gemini API client if configured."""
        if settings.is_gemini_configured:
            try:
                import google.generativeai as genai
                genai.configure(api_key=settings.gemini_api_key)
                self._client = genai.GenerativeModel(self.model_name)
                print("Gemini API client initialized successfully.")
            except Exception as e:
                print(f"Error initializing Gemini client: {e}")

    def _call_gemini(self, prompt: str, json_mode: bool = False) -> str:
        """Helper to call Gemini API, falls back to None if not configured or on error."""
        if self._client:
            try:
                generation_config = {}
                if json_mode:
                    generation_config = {"response_mime_type": "application/json"}
                
                response = self._client.generate_content(
                    prompt,
                    generation_config=generation_config
                )
                return response.text.strip()
            except Exception as e:
                print(f"Gemini API call failed: {e}")
        return ""

    # 1. INTAKE AGENT
    def run_intake_agent(self, user_input: str, user_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Parses raw text/speech transcription to extract task details.
        Returns: { title, deadline, estimated_effort, priority, details }
        """
        db_service.add_agent_log(user_id, "Intake Agent", f"Analyzing user task intake: '{user_input}'...")
        
        now = datetime.datetime.now()
        now_str = now.strftime("%Y-%m-%d %I:%M %p (weekday: %A)")
        
        prompt = f"""
You are the Intake Agent for 'Clutch', a proactive productivity tool.
Analyze the user's task description and extract the task metadata.

Current Time Reference: {now_str}

User task input: "{user_input}"

Extract the following details as JSON:
{{
  "title": "A short, action-oriented title of the task",
  "deadline": "ISO-8601 string representing the exact date and time of the deadline. Interpret relative terms like 'Sunday 11pm', 'tomorrow morning', 'in 3 hours' relative to the Current Time Reference.",
  "estimated_effort": "Float representing the estimated total hours required to finish the task (default to 3.0 if not specified)",
  "priority": "One of 'high', 'medium', or 'low' based on words like 'urgent', 'must', 'important', or deadlines.",
  "details": "A descriptive note elaborating on the task based on the user's input"
}}

Provide ONLY the valid JSON block. Do not include markdown code fence blocks (like ```json).
"""
        response_text = self._call_gemini(prompt, json_mode=True)
        
        if response_text:
            try:
                # Remove code fence wrapper if Gemini added it despite instructions
                cleaned_response = re.sub(r"^```json\s*|```$", "", response_text, flags=re.MULTILINE).strip()
                parsed = json.loads(cleaned_response)
                db_service.add_agent_log(user_id, "Intake Agent", f"Extracted task successfully: '{parsed.get('title')}'")
                return parsed
            except Exception as e:
                print(f"Error parsing Gemini Intake response: {e}. Raw response: {response_text}")
                
        # Mock Fallback Mode
        db_service.add_agent_log(user_id, "Intake Agent", "Running in Mock Mode. Simulating metadata extraction...")
        
        # Simple rule-based parser for Mock mode
        title = "New Task"
        effort = 3.0
        priority = "medium"
        details = f"Extracted from: {user_input}"
        
        # Clean title rules
        if "project" in user_input.lower():
            title = "Submit College Project"
            effort = 4.5
            priority = "high"
        elif "study" in user_input.lower() or "exam" in user_input.lower():
            title = "Study for Exam"
            effort = 6.0
            priority = "high"
        elif "buy" in user_input.lower() or "groceries" in user_input.lower():
            title = "Buy Groceries"
            effort = 1.0
            priority = "low"
        elif "call" in user_input.lower() or "meet" in user_input.lower():
            title = "Scheduled Call/Meeting"
            effort = 1.5
            priority = "medium"
            
        # Parse relative sunday deadline for college project test case
        deadline_dt = now + datetime.timedelta(days=2)
        if "sunday" in user_input.lower():
            days_ahead = 6 - now.weekday()
            if days_ahead <= 0:  # Target is next week's Sunday if today is Sunday
                days_ahead += 7
            deadline_dt = now.replace(hour=23, minute=0, second=0, microsecond=0) + datetime.timedelta(days=days_ahead)
        elif "tomorrow" in user_input.lower():
            deadline_dt = now.replace(hour=18, minute=0, second=0, microsecond=0) + datetime.timedelta(days=1)
        elif "hours" in user_input.lower():
            match = re.search(r"(\d+)\s*hours?", user_input.lower())
            if match:
                hours = int(match.group(1))
                deadline_dt = now + datetime.timedelta(hours=hours)

        parsed_task = {
            "title": title,
            "deadline": deadline_dt.isoformat(),
            "estimated_effort": effort,
            "priority": priority,
            "details": details
        }
        db_service.add_agent_log(user_id, "Intake Agent", f"Mock Extracted: '{parsed_task['title']}' (Deadline: {parsed_task['deadline']})")
        return parsed_task

    # 2. PLANNER AGENT
    def run_planner_agent(self, task: Dict[str, Any], user_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        Creates subtask breakdowns and daily micro-goals.
        Returns: List of subtasks: [ { "title": str, "estimated_effort": float, "completed": bool } ]
        """
        db_service.add_agent_log(user_id, "Planner Agent", f"Breaking down task '{task['title']}' into micro-goals...")
        
        prompt = f"""
You are the Planner Agent for 'Clutch'.
Break down the task '{task['title']}' into 3-5 subtasks, assigning estimated effort hours to each.
The sum of subtask effort hours should roughly match the task's estimated effort of {task.get('estimated_effort', 3.0)} hours.

Task Details: {task.get('details', '')}
Deadline: {task.get('deadline', '')}

Provide the output as JSON array:
[
  {{
    "title": "Subtask Name",
    "estimated_effort": 1.5,
    "completed": false
  }}
]

Provide ONLY the valid JSON block.
"""
        response_text = self._call_gemini(prompt, json_mode=True)
        if response_text:
            try:
                cleaned_response = re.sub(r"^```json\s*|```$", "", response_text, flags=re.MULTILINE).strip()
                parsed = json.loads(cleaned_response)
                db_service.add_agent_log(user_id, "Planner Agent", f"Generated {len(parsed)} subtasks.")
                return parsed
            except Exception as e:
                print(f"Error parsing Gemini Planner response: {e}")
                
        # Mock Fallback
        effort = task.get("estimated_effort", 3.0)
        sub_effort_1 = round(effort * 0.25, 1)
        sub_effort_2 = round(effort * 0.50, 1)
        sub_effort_3 = round(effort - sub_effort_1 - sub_effort_2, 1)
        
        mock_subtasks = [
            {"title": "Initial research, environment setup, and outline", "estimated_effort": max(0.5, sub_effort_1), "completed": False},
            {"title": "Core implementation of logic and features", "estimated_effort": max(1.0, sub_effort_2), "completed": False},
            {"title": "Testing, styling fixes, and review", "estimated_effort": max(0.5, sub_effort_3), "completed": False}
        ]
        db_service.add_agent_log(user_id, "Planner Agent", "Mock Plan: Generated 3 development stages.")
        return mock_subtasks

    # 3. AVOIDANCE DETECTOR AGENT / SCOPE NEGOTIATOR
    def run_avoidance_agent(self, task: Dict[str, Any], hours_untouched: float, hours_remaining: float, user_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        Runs negotiation analysis and creates 3 customized options to get back on track.
        Returns: List of negotiation options: [ { "type": "cut_scope"|"reschedule"|"emergency", "description": str, "details": str } ]
        """
        db_service.add_agent_log(
            user_id, "Avoidance Detector Agent",
            f"Analyzing procrastination behavior for '{task['title']}'. Untouched for {hours_untouched:.1f} hrs, due in {hours_remaining:.1f} hrs."
        )
        
        prompt = f"""
You are the Avoidance Detector Agent for 'Clutch'.
The user has neglected the task '{task['title']}' for {hours_untouched:.1f} hours, and has only {hours_remaining:.1f} hours remaining.
The estimated remaining effort is {task.get('estimated_effort', 3.0)} hours.

We must negotiate options to resolve this bottleneck. Create 3 distinct paths forward:
1. "cut_scope": Reduce features or criteria of the task to fit the remaining time.
2. "reschedule": Move other low-priority events on the calendar to make room.
3. "emergency": Trigger a 2-hour high-pressure hyper-focused finish plan.

Format the response as a JSON array:
[
  {{
    "type": "cut_scope",
    "description": "Short heading of option",
    "details": "Explanation of what to cut, estimate of hours saved."
  }},
  {{
    "type": "reschedule",
    "description": "Short heading of option",
    "details": "Explanation of what calendar items can be moved."
  }},
  {{
    "type": "emergency",
    "description": "Short heading of option",
    "details": "Explanation of the panic-mode strategy."
  }}
]

Provide ONLY the valid JSON block.
"""
        response_text = self._call_gemini(prompt, json_mode=True)
        if response_text:
            try:
                cleaned_response = re.sub(r"^```json\s*|```$", "", response_text, flags=re.MULTILINE).strip()
                parsed = json.loads(cleaned_response)
                db_service.add_agent_log(user_id, "Avoidance Detector Agent", "Formulated 3 custom scope negotiations.")
                return parsed
            except Exception as e:
                print(f"Error parsing Gemini Avoidance response: {e}")
                
        # Mock Fallback
        mock_options = [
            {
                "type": "cut_scope",
                "description": "Reduce Feature Scope",
                "details": f"Cut additional bonus sections or optional test coverage. Focus strictly on the minimum viable requirements. Saves approximately {task.get('estimated_effort', 3.0) * 0.4:.1f} hours."
            },
            {
                "type": "reschedule",
                "description": "Reschedule Non-Essential Events",
                "details": "Defer low-priority items on your calendar (e.g., Gym session, social calls) to next week, reclaiming 2-3 hours of dedicated work blocks."
            },
            {
                "type": "emergency",
                "description": "Activate Emergency Survival Mode",
                "details": "Condense all work into a hyper-focused 2-hour sprint. Clutch will create a minute-by-minute execution timeline and a Google Doc template."
            }
        ]
        db_service.add_agent_log(user_id, "Avoidance Detector Agent", "Mock Plan: Created standard negotiation scenarios.")
        return mock_options

    # 4. EMERGENCY MODE AGENT
    def run_emergency_agent(self, task: Dict[str, Any], user_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Creates a survival plan (120 minutes) and templates for blank-page paralysis.
        Returns: { survival_plan: [ { time_range: str, task: str } ], doc_template: str }
        """
        db_service.add_agent_log(user_id, "Emergency Mode Agent", f"🚨 Generating emergency survival plan for '{task['title']}'...")
        
        prompt = f"""
You are the Emergency Mode Agent for 'Clutch'.
The user has triggered emergency mode on '{task['title']}' with only 2 hours left before the deadline.
We must construct a minute-by-minute tactical survival plan spanning 120 minutes.

Task Details: {task.get('details', '')}
Current Subtasks: {json.dumps(task.get('subtasks', []))}

Generate a JSON object containing:
1. "survival_plan": An array of time intervals spanning the 120 minutes with specific tasks to avoid blank-page block.
2. "doc_template": A markdown boilerplate outline the user can copy or put in a Google Doc to get started instantly.

Format structure:
{{
  "survival_plan": [
    {{ "time_range": "Minute 0 - 20", "task": "Action description" }},
    {{ "time_range": "Minute 20 - 75", "task": "Action description" }}
  ],
  "doc_template": "# Markdown content here..."
}}

Provide ONLY the valid JSON block.
"""
        response_text = self._call_gemini(prompt, json_mode=True)
        if response_text:
            try:
                cleaned_response = re.sub(r"^```json\s*|```$", "", response_text, flags=re.MULTILINE).strip()
                parsed = json.loads(cleaned_response)
                db_service.add_agent_log(user_id, "Emergency Mode Agent", "Generated survival schedule and Google Doc boilerplate.")
                return parsed
            except Exception as e:
                print(f"Error parsing Gemini Emergency response: {e}")
                
        # Mock Fallback
        mock_plan = {
            "survival_plan": [
                {"time_range": "0 - 15 mins", "task": "Isolate yourself. Turn off notifications. Read the prompt requirements and write down the bare minimum structure."},
                {"time_range": "15 - 75 mins", "task": "Core development / drafting phase. Code/write without editing. Solve the primary functional requirement first."},
                {"time_range": "75 - 105 mins", "task": "Integration & Assembly. Put parts together. Verify it runs, compiles, or renders correctly."},
                {"time_range": "105 - 120 mins", "task": "Wrap up and submit. Create files, review the checklist, deploy/upload. Don't polish, just submit."}
            ],
            "doc_template": f"""# Clutch Emergency Template: {task['title']}

## 🚨 MISSION CRITICAL GOAL
Briefly write the 1-sentence outcome that counts as a pass.

## 🛠️ CORE SPECIFICATIONS
1. [Core requirement A - Focus first]
2. [Core requirement B - Focus second]

## 📝 EXECUTIVE DRAFT / BOILERPLATE
*Double-click this section and start dumping raw thoughts. Do not edit spelling or structure yet.*

## 🏁 DELIVERABLES CHECKLIST
- [ ] Working version uploaded
- [ ] Screenshots / build logs verified
- [ ] Submission portal clicked
"""
        }
        db_service.add_agent_log(user_id, "Emergency Mode Agent", "Mock Plan: Created standard 120-minute survival path.")
        return mock_plan

    # 5. AUTOPSY AGENT
    def run_autopsy_agent(self, task: Dict[str, Any], user_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Analyzes task history and provides behavioral insights/patterns.
        Returns: { status: str, analysis: str, behavioral_insight: str }
        """
        db_service.add_agent_log(user_id, "Autopsy Agent", f"Analyzing task lifecycle for '{task['title']}'...")
        
        status = task.get("status", "completed")
        prompt = f"""
You are the Autopsy Agent for 'Clutch'.
Analyze the lifecycle of this task and provide a productivity autopsy.
Task Name: {task['title']}
Status: {status}
Estimated Effort: {task.get('estimated_effort')} hours
Created: {task.get('created_at')}
Last Touched: {task.get('last_touched')}
Deadline: {task.get('deadline')}
Intervention Triggered: {task.get('intervention_triggered')}
Emergency Mode Triggered: {task.get('emergency_mode_active')}

Generate a JSON object:
{{
  "status": "met" or "missed",
  "analysis": "A detailed 2-3 sentence breakdown of how the timeline progressed, highlighting delays or positive execution.",
  "behavioral_insight": "A single, powerful, personalized insight about the user's patterns. For example: 'You delay starting design tasks on Mondays by 4 hours, but thrive on night sprints. Let's schedule future work blocks after 8 PM.'"
}}

Provide ONLY the valid JSON block.
"""
        response_text = self._call_gemini(prompt, json_mode=True)
        if response_text:
            try:
                cleaned_response = re.sub(r"^```json\s*|```$", "", response_text, flags=re.MULTILINE).strip()
                parsed = json.loads(cleaned_response)
                db_service.add_agent_log(user_id, "Autopsy Agent", "Compiled task autopsy insight successfully.")
                return parsed
            except Exception as e:
                print(f"Error parsing Gemini Autopsy response: {e}")
                
        # Mock Fallback
        is_missed = task.get("status") in ["missed", "delayed"] or task.get("emergency_mode_active")
        mock_autopsy = {
            "status": "missed" if is_missed else "met",
            "analysis": (
                f"For the task '{task['title']}', you triggered Emergency Mode in the final hours. "
                "Although the task was completed, the workflow suffered from severe procrastination and lack of early touch patterns."
                if is_missed else
                f"You completed '{task['title']}' ahead of schedule. Regular updates and work block adherence prevented emergency mode activation."
            ),
            "behavioral_insight": (
                "Insight: You delay starting tasks with a 'high' priority until the last 72 hours. Next time, let's schedule an easy 15-minute 'zero-friction warm-up block' on day one."
                if is_missed else
                "Insight: You work best in 1.5-hour blocks scheduled in the late afternoon (3 PM - 5 PM). Let's prioritize scheduling work blocks in this window."
            )
        }
        db_service.add_agent_log(user_id, "Autopsy Agent", "Mock Plan: Created behavioral insights.")
        return mock_autopsy

gemini_service = GeminiService()
