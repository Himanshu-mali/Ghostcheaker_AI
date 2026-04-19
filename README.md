# GhostChecker AI

GhostChecker AI is a Phase 1 MVP web application for analyzing recorded Zoom/Google Meet videos and classifying participants as:

- **Present**
- **Ghost** (logged in but inactive / low activity)
- **Absent**

This MVP uses **simulated AI logic** (randomized output) so the product flow can be tested end-to-end before real OpenCV/ML integration.

## Project Structure

```text
/project
  index.html   # Single-file frontend UI
  server.py    # Flask backend API + SQLite storage
```

## Features (Phase 1)

- User signup/login
- Token authentication (Bearer token)
- 7-day trial model
- One-device-per-account restriction
- MP4 upload endpoint
- Simulated attendance analysis
- Results dashboard-ready JSON response
- Payment status check endpoint (gateway integration planned for Phase 3)

## API Endpoints

- `POST /signup`
- `POST /login`
- `POST /upload`
- `GET /results/<job_id>`
- `GET /payment/status`
- `GET /health`

## Local Setup

1. Create a virtual environment (recommended):
   ```bash
   python -m venv .venv
   source .venv/bin/activate
   ```
2. Install dependencies:
   ```bash
   pip install flask werkzeug
   ```
3. Run the backend:
   ```bash
   python project/server.py
   ```
4. Open `project/index.html` in your browser.

> Frontend default backend URL: `http://localhost:5000`

## Quick Usage Flow

1. Signup with email/password.
2. Login with email/password/device ID.
3. Upload an `.mp4` recording.
4. View summary + participant table.
5. Download JSON report.

## Notes

- This MVP currently generates fake attendance output.
- Replace `build_fake_result()` in `project/server.py` during Phase 2 with real frame extraction + face/activity logic.
- Stripe/Razorpay integration should be added in Phase 3.
