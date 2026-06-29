import datetime
from dateutil import parser
from typing import List, Dict, Any, Tuple, Optional
from backend.config import settings
from backend.services.db_service import db_service
from backend.services.google_auth_service import google_auth_service

class CalendarService:
    def get_events(self, user_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """Retrieves calendar events. Uses Google Calendar API if authenticated, otherwise local DB."""
        if user_id and google_auth_service.is_authenticated(user_id):
            try:
                service = google_auth_service.get_calendar_service(user_id)
                now_utc = datetime.datetime.utcnow()
                time_min = (now_utc - datetime.timedelta(days=2)).isoformat() + 'Z'
                time_max = (now_utc + datetime.timedelta(days=14)).isoformat() + 'Z'

                events_result = service.events().list(
                    calendarId='primary',
                    timeMin=time_min,
                    timeMax=time_max,
                    singleEvents=True,
                    orderBy='startTime'
                ).execute()

                google_events = events_result.get('items', [])
                formatted_events = []
                for ge in google_events:
                    start = ge.get('start', {}).get('dateTime') or ge.get('start', {}).get('date')
                    end = ge.get('end', {}).get('dateTime') or ge.get('end', {}).get('date')
                    if not start or not end:
                        continue

                    description = ge.get('description', '')
                    is_work_block = False
                    task_id = None
                    if "[Clutch Focus Block]" in description:
                        is_work_block = True
                        parts = description.split("task_id:")
                        if len(parts) > 1:
                            task_id = parts[1].strip()
                    elif ge.get('summary', '').startswith("Clutch: Focus on"):
                        is_work_block = True

                    formatted_events.append({
                        "id": ge.get('id'),
                        "summary": ge.get('summary', 'No Title'),
                        "start": start,
                        "end": end,
                        "is_work_block": is_work_block,
                        "task_id": task_id,
                        "user_id": user_id
                    })
                db_service.save_calendar_events(formatted_events, user_id)
                return formatted_events
            except Exception as e:
                print(f"Error fetching from Google Calendar, falling back to local DB: {e}")

        # Local DB fallback (scoped to user)
        events = db_service.get_calendar_events(user_id)
        if not events:
            events = self._generate_baseline_mock_events(user_id)
            db_service.save_calendar_events(events, user_id)
        return events

    def _generate_baseline_mock_events(self, user_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """Generates realistic baseline meetings, classes, and sleep blocks."""
        base_events = []
        now = datetime.datetime.now()

        def make_event(title, day_offset, start_hour, start_minute, duration_hours,
                       is_work_block=False, task_id=None) -> Dict[str, Any]:
            event_date = now + datetime.timedelta(days=day_offset)
            start = event_date.replace(hour=start_hour, minute=start_minute, second=0, microsecond=0)
            end = start + datetime.timedelta(hours=duration_hours)
            return {
                "id": f"mock-event-{day_offset}-{start_hour}-{start_minute}",
                "summary": title,
                "start": start.isoformat(),
                "end": end.isoformat(),
                "is_work_block": is_work_block,
                "task_id": task_id,
                "user_id": user_id
            }

        for i in range(-1, 8):
            day_of_week = (now + datetime.timedelta(days=i)).weekday()
            if day_of_week < 5:
                base_events.append(make_event("CS101 Lecture", i, 10, 0, 1.5))
                base_events.append(make_event("Team Standup Meeting", i, 13, 0, 1.0))
                base_events.append(make_event("Database Lab", i, 15, 30, 2.0))
            else:
                base_events.append(make_event("Brunch with friends", i, 11, 0, 2.0))
                base_events.append(make_event("Gym Session", i, 16, 0, 1.5))
            base_events.append(make_event("Dinner & Wind-down", i, 19, 0, 1.5))
            base_events.append(make_event("Sleep", i, 0, 0, 8.0))

        return base_events

    def schedule_work_blocks(self, task_id: str, title: str, deadline_str: str,
                             effort_hours: float, user_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """Schedules work blocks backwards from the deadline, avoiding existing events."""
        now = datetime.datetime.now()
        deadline = parser.isoparse(deadline_str)
        existing_events = self.get_events(user_id)
        existing_events = [e for e in existing_events if e.get("task_id") != task_id]

        busy_intervals: List[Tuple[datetime.datetime, datetime.datetime]] = []
        for e in existing_events:
            try:
                start = parser.isoparse(e["start"])
                end = parser.isoparse(e["end"])
                if end > now and start < deadline:
                    busy_intervals.append((start, end))
            except Exception:
                continue

        work_start_hour = 8
        work_end_hour = 23
        scheduled_blocks: List[Dict[str, Any]] = []
        remaining_hours = effort_hours
        current_time = deadline
        cutoff_time = now
        block_counter = 1

        while remaining_hours > 0 and current_time > cutoff_time:
            block_size = min(2.0, remaining_hours)
            candidate_end = current_time
            candidate_start = candidate_end - datetime.timedelta(hours=block_size)
            cand_day_start = candidate_start.replace(hour=work_start_hour, minute=0, second=0, microsecond=0)
            cand_day_end = candidate_start.replace(hour=work_end_hour, minute=0, second=0, microsecond=0)

            if candidate_start < cand_day_start:
                previous_day = candidate_start - datetime.timedelta(days=1)
                current_time = previous_day.replace(hour=work_end_hour, minute=0, second=0, microsecond=0)
                continue
            if candidate_end > cand_day_end:
                current_time = cand_day_end
                continue

            overlap = False
            for b_start, b_end in busy_intervals:
                if candidate_start < b_end and b_start < candidate_end:
                    overlap = True
                    current_time = b_start
                    break

            if not overlap:
                block_id = f"work-block-{task_id}-{block_counter}"
                new_block = {
                    "id": block_id,
                    "summary": f"Clutch: Focus on '{title}' (Block {block_counter})",
                    "start": candidate_start.isoformat(),
                    "end": candidate_end.isoformat(),
                    "is_work_block": True,
                    "task_id": task_id,
                    "user_id": user_id
                }
                scheduled_blocks.append(new_block)
                remaining_hours -= block_size
                block_counter += 1
                current_time = candidate_start

            if not overlap and remaining_hours > 0:
                current_time = current_time - datetime.timedelta(minutes=30)

        scheduled_blocks = sorted(scheduled_blocks, key=lambda x: x["start"])

        # Sync to Google Calendar if authenticated
        if user_id and google_auth_service.is_authenticated(user_id):
            try:
                service = google_auth_service.get_calendar_service(user_id)
                now_utc = datetime.datetime.utcnow()
                time_min = (now_utc - datetime.timedelta(days=2)).isoformat() + 'Z'
                events_result = service.events().list(
                    calendarId='primary', timeMin=time_min, singleEvents=True
                ).execute()
                for ge in events_result.get('items', []):
                    desc = ge.get('description', '')
                    if "[Clutch Focus Block]" in desc and f"task_id:{task_id}" in desc.replace(" ", ""):
                        try:
                            service.events().delete(calendarId='primary', eventId=ge['id']).execute()
                        except Exception as de:
                            print(f"Error deleting old block {ge['id']}: {de}")

                for block in scheduled_blocks:
                    event_body = {
                        'summary': block['summary'],
                        'description': f"[Clutch Focus Block] task_id: {task_id}",
                        'start': {'dateTime': block['start']},
                        'end': {'dateTime': block['end']},
                    }
                    created = service.events().insert(calendarId='primary', body=event_body).execute()
                    block['id'] = created.get('id')
            except Exception as e:
                print(f"Error syncing blocks to Google Calendar: {e}")

        all_events = existing_events + scheduled_blocks
        db_service.save_calendar_events(all_events, user_id)

        db_service.add_agent_log(
            user_id, "Planner Agent",
            f"Scheduled {len(scheduled_blocks)} work blocks backwards from deadline for '{title}' "
            f"(Total {effort_hours - remaining_hours:.1f}/{effort_hours} hrs)."
        )
        return scheduled_blocks

calendar_service = CalendarService()
