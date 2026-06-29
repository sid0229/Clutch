# Clutch ⚡️ Proactive AI Agent Productivity Platform

Clutch is not just another reminder application — it is a proactive autonomous productivity platform that monitors your task list and calendar, auto-schedules work blocks, intervenes on procrastination, executes crisis workflows, and conducts post-deadline autopsies.

---

## 🤖 The Agentic Loop

Clutch runs a chained, multi-agent pipeline:

1. **Intake Agent (Step 1):** Uses natural language parsing (text or browser voice speech recognition) to parse task entries and map metadata (deadline, effort allocation, priority, description) with zero form-filling.
2. **Planner Agent (Step 2):** Scans your calendar for free time blocks and auto-schedules focus blocks backwards from your task deadline.
3. **Avoidance Detector Agent (Step 3):** Watches task engagement patterns. If a task remains untouched for 24 hours within 72 hours of its deadline, it intercepts with a scope negotiation (choices to cut scope, defer events, or activate emergency mode).
4. **Emergency Mode Agent (Step 4):** Triggerable at any point (with a full-screen takeover). It generates a minute-by-minute 120-minute action checklist and generates Google Doc templates to cure blank-page paralysis.
5. **Autopsy Agent (Step 5):** Automatically fires post-deadline (met or missed) to analyze timeline trends and deliver a Vertex AI behavioral insight.

---

## 🎨 Product Interface

Clutch is designed with a premium, calm, macOS-inspired UI:
* **Mac-Like Cards & Borders:** Clean, rounded surfaces with soft shadows and no visual clutter.
* **Dual Theme System:** Light and dark mode support.
* **Avoidance Slider:** Clean, colored progress bar indicating procrastination risk (Green $\rightarrow$ Amber $\rightarrow$ Red).
* **Digital Commitment Contracts:** Digital contract signature flows for accountability.

---

## 🛠️ Local Development Setup

### 1. Prerequisite: API Credentials Setup
Create a `.env` file in the `backend/` directory (you can copy the template from `backend/.env.example`):
```bash
cp backend/.env.example backend/.env
```
Fill in the following:
* `GEMINI_API_KEY`: Your Gemini API key from Google AI Studio.
* `FIREBASE_DATABASE_URL`: Your Realtime Database URL.
* Move your Firebase Service Account private key JSON to `backend/firebase-service-account.json`.
* *(Optional)* `GOOGLE_CLIENT_ID` & `GOOGLE_CLIENT_SECRET` for calendar and documents OAuth.

*Note: If credentials are not provided, Clutch automatically falls back to **Local Mock Mode**, utilizing `backend/db.json` and local templates so the entire app remains fully functional.*

### 2. Run the Backend (FastAPI)
```bash
# Set up a virtual environment (Python 3.12 recommended)
/opt/homebrew/bin/python3.12 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r backend/requirements.txt

# Run the backend API server
export PYTHONPATH=.
python backend/main.py
```
*The backend API will run on `http://localhost:8000`.*

### 3. Run the Frontend (Next.js 14)
```bash
# Navigate to frontend folder
cd frontend

# Install package dependencies
npm install

# Start Next.js development server
npm run dev
```
*The web dashboard will run on `http://localhost:3000`.*

---

## ☁️ Google Cloud Run Deployment

Both the frontend and backend are Dockerized and optimized for Google Cloud Run.

### Step 1: Deploy Backend (FastAPI)
```bash
cd backend
gcloud run deploy clutch-backend \
  --source . \
  --region us-central1 \
  --allow-unauthenticated
```
Copy the Service URL printed upon completion (e.g., `https://clutch-backend-xxxxxx.a.run.app`).

### Step 2: Configure Frontend API Target
Open `frontend/src/app/page.tsx` and update the `backendUrl` variable:
```typescript
const backendUrl = "https://clutch-backend-xxxxxx.a.run.app"; // Replace with your backend URL
```

### Step 3: Deploy Frontend (Next.js)
```bash
cd ../frontend
gcloud run deploy clutch-frontend \
  --source . \
  --region us-central1 \
  --allow-unauthenticated
```
Google Cloud will provide your live URL (e.g., `https://clutch-frontend-xxxxxx.a.run.app`).
