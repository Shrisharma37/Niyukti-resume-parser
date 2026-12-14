# Standalone Resume Parsing System

A lightweight, production-oriented Resume Parsing System built with **FastAPI**, **Pydantic v2**, **PyMuPDF**, **python-docx**, **OpenAI API** (strictly for Projects & Experience), **MongoDB (PyMongo)**, and a **Vanilla HTML5 / CSS3 / JavaScript** frontend.

---

## Architecture Overview

1. **Deterministic Python Extraction (No AI)**
   - **Profile**: Name, email, phone, location, GitHub, LinkedIn, and portfolio URLs.
   - **Education**: Degree, institution, specialization, years, CGPA, backlogs, Class 10 %, and Class 12 %.
   - **Technical Skills**: Explicit skills extracted deterministically.
   - **Certifications & Achievements**: Extracted via deterministic rules and dictionaries.

2. **Isolated AI Extraction (Projects & Experience Only)**
   - Only isolated `Projects` and `Experience` text is sent to OpenAI (`gpt-4o-mini` by default).
   - If both sections are absent, the OpenAI API is not called.

3. **Target Output Mapping (`resume_mapper.py`)**
   - Maps internal `ResumeCanonicalSchema` to the fixed `TargetResumeSchema` (`profile`, `education`, `technical_skills`, `projects`, `experience`, `certifications`) without altering the core extraction engine.

4. **Separated Parse & Persistence Workflow**
   - `POST /api/resumes/parse`: Parses the uploaded PDF/DOCX and returns `{ parse_id, status, filename, data }` **without** saving to MongoDB.
   - `POST /api/resumes/save`: Triggered when the user clicks **View JSON**. Validates `data` with Pydantic v2 and persists `{ parse_id, data, filename, created_at }` idempotently using a unique index on `parse_id` without re-running the parser.

---

## Project Structure

```text
├── frontend/
│   ├── index.html
│   ├── css/
│   │   └── style.css
│   └── js/
│       └── app.js
└── backend/
    ├── app/
    │   ├── main.py
    │   ├── api/routes/resumes.py
    │   ├── core/ (config.py, database.py)
    │   ├── repositories/resume_repository.py
    │   ├── schemas/resume_schema.py
    │   └── services/ (text_extractor.py, section_detector.py, deterministic_parser.py, ai_extractor.py, text_cleaner.py, resume_mapper.py, resume_service.py)
    ├── requirements.txt
    └── .env.example
```

## Setup & Run

```bash
cd backend

# Create and activate virtual environment
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Configure environment variables
cp .env.example .env
# Edit .env with your OPENAI_API_KEY and MONGODB_URI

# Start the FastAPI server (serves both API and HTML frontend)
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

- **Web UI**: `http://localhost:8000/`
- **API Docs**: `http://localhost:8000/docs`
- **Health Check**: `http://localhost:8000/health`

---

## Running Tests

```bash
cd backend
pytest tests/ -v
```
# Niyukti-resume-parser
