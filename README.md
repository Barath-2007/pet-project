# PET HUB — All-in-One Pet Care Management and E-Commerce Platform

PET HUB brings together a **Pet Clinic**, **Pet Grooming Studio**, **Pet Boarding Facilities**, and **Pet Accessories & Food Shop** in one responsive Python/Flask web application backed by SQLite.

## Current Progress: Stage 1 (Project Setup and Foundation)

Implemented in Stage 1:
- Organized Flask project structure (`app.py`, `config.py`, `database/`, `routes/`, `templates/`, `static/`).
- Separated `DevelopmentConfig` and `ProductionConfig` with safe session cookie settings.
- Reusable SQLite database connection helper (`database/db.py`) with `PRAGMA foreign_keys = ON`.
- Initial responsive foundation homepage (`templates/base.html`, `templates/index.html`, `static/css/style.css`, `static/js/main.js`).

## Deploy on Vercel

Vercel finds the `app` object in `app.py` automatically. No `vercel.json` is needed.

Set these environment variables in the Vercel project settings:

- `FLASK_ENV` = `production`
- `SECRET_KEY` = a long random string

Important limits on Vercel:

- The filesystem is read-only, except for `/tmp`. The app puts the SQLite file in `/tmp` when it runs on Vercel.
- A file in `/tmp` does not persist. Data is lost when the function stops. Use a hosted database before you store real data.
- Set `DATABASE_PATH` to use a database file at another location.

## Setup & Run Instructions (Windows PowerShell)

1. Create and activate a virtual environment:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
2. Install dependencies:
   ```powershell
   pip install -r requirements.txt
   ```
3. Run the Flask development server:
   ```powershell
   python app.py
   ```
4. Open in your browser:
   - `http://127.0.0.1:5000`
