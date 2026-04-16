# ARP Global Capital — ID Document Field Extractor

A production CrewAI application that uses **Claude Sonnet 4 vision** to extract structured data from identity documents (passports, driver's licenses, national IDs). Includes a **Streamlit UI** for drag-and-drop file upload with side-by-side document preview and JSON output.

---

## Table of Contents

1. [What It Does](#what-it-does)
2. [Project Structure](#project-structure)
3. [Architecture & Data Flow](#architecture--data-flow)
4. [Prerequisites](#prerequisites)
5. [Local Setup & Running](#local-setup--running)
6. [Environment Variables Reference](#environment-variables-reference)
7. [Output Schema](#output-schema)
8. [Deployment — Streamlit Community Cloud](#deployment--streamlit-community-cloud)
9. [Deployment — Docker (Self-Hosted / VPS)](#deployment--docker-self-hosted--vps)
10. [Troubleshooting](#troubleshooting)

---

## What It Does

| Step | What Happens |
|------|-------------|
| 1 | User uploads a PNG, JPG, or PDF via the Streamlit UI |
| 2 | The file is saved to a secure OS temp directory |
| 3 | A CrewAI agent receives the local file path |
| 4 | The `DocumentCompressorTool` converts the file to a compressed JPEG (using PyMuPDF for local PDFs — no external API needed) |
| 5 | The compressed image is sent to **Claude Sonnet 4** via the Anthropic vision API |
| 6 | The agent returns a structured JSON object with 8 extracted fields |
| 7 | The UI renders the original document on the left and the JSON + field summary on the right |

---

## Project Structure

```
ARPScraper/
│
├── app.py                              # Streamlit UI (entry point for the web app)
├── pyproject.toml                      # Project metadata & dependencies
├── uv.lock                             # Locked dependency tree (commit this)
├── .env                                # API keys — NOT committed to git
├── .gitignore
├── README.md
│
├── knowledge/
│   └── user_preference.txt             # Optional CrewAI knowledge source context
│
└── src/
    └── production_document_field_extractor/
        │
        ├── __init__.py
        ├── main.py                     # CLI entry point (crewai run)
        ├── crew.py                     # Agent, Task, and Crew wiring
        │
        ├── config/
        │   ├── agents.yaml             # Agent roles, goals, and backstory
        │   └── tasks.yaml              # Task descriptions and expected JSON schema
        │
        └── tools/
            ├── __init__.py
            ├── document_compressor.py  # PDF/image → compressed JPEG → base64
            ├── image_optimizer.py      # Image → resized JPEG → base64
            └── custom_tool.py          # Unused scaffold stub (ignore)
```

### Key Files Explained

| File | Purpose |
|------|---------|
| `app.py` | Streamlit frontend. Handles upload, preview, crew invocation, and result display |
| `crew.py` | Defines the single `document_extraction_specialist` agent powered by Claude Sonnet 4 |
| `agents.yaml` | Agent persona: role, goal, and backstory injected into the LLM prompt |
| `tasks.yaml` | Task instructions + the 8-field JSON schema the agent must return |
| `document_compressor.py` | Reads local PDFs/images, converts to JPEG, returns base64. Uses PyMuPDF for local PDFs and the pdf.co API for remote URLs |
| `image_optimizer.py` | Reads local images or remote URLs, resizes to ≤1200 px width, compresses to JPEG 85% |

---

## Architecture & Data Flow

```
User uploads file (Streamlit)
        │
        ▼
app.py saves file to OS temp dir
(e.g. /tmp/tmpABCD.pdf or C:\Users\...\AppData\Local\Temp\tmpABCD.pdf)
        │
        ▼
crew.kickoff(inputs={"document_path": "/tmp/tmpABCD.pdf"})
        │
        ▼
tasks.yaml interpolates {document_path} → absolute path string
        │
        ▼
Agent: document_extraction_specialist (Claude Sonnet 4)
        │
        ├──► DocumentCompressorTool(document_url="/tmp/tmpABCD.pdf")
        │         │
        │         ├── Local path detected → read bytes from disk
        │         ├── If PDF → PyMuPDF renders page 1 at 150 DPI → PNG bytes
        │         ├── If image → read raw bytes directly
        │         └── PIL compresses to JPEG 75%, max 1200px → base64 string
        │
        ▼
Agent sends base64 image to Claude Sonnet 4 vision API
        │
        ▼
Claude extracts 8 fields and returns JSON string
        │
        ▼
app.py parses result.raw → st.json() + metric grid
```

---

## Prerequisites

| Requirement | Version | Notes |
|-------------|---------|-------|
| Python | ≥ 3.10, < 3.14 | 3.11 or 3.12 recommended |
| uv | latest | Fast Python package manager |
| Anthropic API key | — | Claude Sonnet 4 access required |
| Git | any | For cloning / deployment |

---

## Local Setup & Running

### 1. Clone the repository

```bash
git clone <your-repo-url>
cd ARPScraper
```

### 2. Install uv (if not already installed)

```bash
pip install uv
```

### 3. Install all dependencies

```bash
uv sync
```

This reads `pyproject.toml` and `uv.lock` and installs everything into a local `.venv`.

### 4. Install Streamlit and PyMuPDF

These are UI/display dependencies not yet in `pyproject.toml`. Add them once:

```bash
uv add streamlit pymupdf
```

This updates both `pyproject.toml` and `uv.lock` automatically.

### 5. Create your `.env` file

```bash
cp .env.example .env   # if an example exists, otherwise create it manually
```

Open `.env` and add:

```
ANTHROPIC_API_KEY=sk-ant-api03-...
```

> The `PDF_API_KEY` entry is **optional**. It is only used when the agent processes a remote PDF URL via the pdf.co API. For local file uploads through the UI, PyMuPDF is used instead and no key is needed.

### 6. Run the Streamlit UI

```bash
uv run streamlit run app.py
```

Streamlit will print a local URL (default: `http://localhost:8501`). Open it in your browser.

### 7. (Optional) Run the raw CrewAI CLI

```bash
uv run crewai run
```

> Note: The CLI entry point in `main.py` currently has a hardcoded placeholder input. Use the Streamlit UI for real document processing.

---

## Environment Variables Reference

| Variable | Required | Description |
|----------|----------|-------------|
| `ANTHROPIC_API_KEY` | **Yes** | Anthropic API key for Claude Sonnet 4. Get one at console.anthropic.com |
| `PDF_API_KEY` | No | pdf.co API key for converting **remote URL** PDFs. Not needed for local uploads |
| `OPENAI_API_KEY` | No | Only needed if you use the crew's `chat_llm` (GPT-4o-mini). Not required for extraction |

---

## Output Schema

The agent always attempts to return a JSON object with these 8 fields:

```json
{
  "document_type":    "drivers_license",
  "full_name":        "Jane Smith",
  "date_of_birth":    "1985-03-22",
  "document_number":  "DL123456789",
  "expiry_date":      "2027-03-22",
  "place_of_birth":   "Los Angeles, CA, USA",
  "place_of_issuance":"California DMV",
  "address":          "456 Oak Avenue, Los Angeles, CA 90210"
}
```

| Field | Format | Notes |
|-------|--------|-------|
| `document_type` | string | `drivers_license`, `passport`, `national_id`, etc. |
| `full_name` | string | Full name exactly as printed |
| `date_of_birth` | `YYYY-MM-DD` | ISO 8601 date |
| `document_number` | string | License/passport/ID number |
| `expiry_date` | `YYYY-MM-DD` | ISO 8601 date |
| `place_of_birth` | string | City, State/Country |
| `place_of_issuance` | string | Issuing authority or location |
| `address` | string | Full residential address as printed |

Fields not visible on the document are returned as `null` or an empty string.

---

## Deployment — Streamlit Community Cloud

Streamlit Community Cloud is the fastest zero-cost deployment path. It deploys directly from a GitHub repository.

### Step 1: Push your code to GitHub

```bash
git add .
git commit -m "Add Streamlit UI and local file support"
git push origin main
```

Make absolutely sure `.env` is listed in `.gitignore` and is **not** committed:

```
# .gitignore (verify these lines exist)
.env
__pycache__/
.venv/
*.pyc
```

### Step 2: Add a `requirements.txt`

Streamlit Community Cloud does not use `uv`. You must provide a standard `requirements.txt`:

```bash
uv pip compile pyproject.toml -o requirements.txt
```

Then open `requirements.txt` and verify it contains at minimum:

```
crewai[anthropic,file-processing,litellm,tools]==1.13.0
streamlit>=1.35.0
pymupdf>=1.24.0
```

Commit and push this file:

```bash
git add requirements.txt
git commit -m "Add requirements.txt for Streamlit Cloud deployment"
git push origin main
```

### Step 3: Add a `packages.txt` (system dependencies for PyMuPDF)

PyMuPDF requires one system-level library on Linux (which Streamlit Cloud uses):

Create a file named `packages.txt` in the project root:

```
libmupdf-dev
```

Commit it:

```bash
git add packages.txt
git commit -m "Add packages.txt for PyMuPDF system dependency"
git push origin main
```

### Step 4: Deploy on Streamlit Community Cloud

1. Go to [share.streamlit.io](https://share.streamlit.io) and sign in with GitHub
2. Click **New app**
3. Select your repository and branch (`main`)
4. Set **Main file path** to: `app.py`
5. Click **Advanced settings** → **Secrets**
6. Add your secrets in TOML format:

```toml
ANTHROPIC_API_KEY = "sk-ant-api03-..."
```

7. Click **Deploy**

> Streamlit reads secrets from the dashboard and injects them as environment variables — identical to a local `.env` file.

### Step 5: Verify deployment

- The app URL will be `https://<your-app-name>.streamlit.app`
- Check the **Manage app** logs if anything fails — the most common issue is a missing secret or a package not in `requirements.txt`

---

## Deployment — Docker (Self-Hosted / VPS)

Use this path if you want to host on your own server (AWS EC2, DigitalOcean Droplet, Azure VM, etc.).

### Step 1: Create a `Dockerfile`

Create `Dockerfile` in the project root:

```dockerfile
FROM python:3.12-slim

# System dependencies for PyMuPDF
RUN apt-get update && apt-get install -y \
    libmupdf-dev \
    mupdf \
    gcc \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy dependency files first (layer cache optimization)
COPY pyproject.toml uv.lock ./

# Install uv
RUN pip install uv

# Install Python dependencies
RUN uv sync --frozen --no-dev

# Copy application code
COPY . .

# Expose Streamlit port
EXPOSE 8501

# Disable Streamlit's browser auto-open and set server options
ENV STREAMLIT_SERVER_HEADLESS=true
ENV STREAMLIT_SERVER_PORT=8501
ENV STREAMLIT_SERVER_ADDRESS=0.0.0.0

# Run the app
CMD ["uv", "run", "streamlit", "run", "app.py"]
```

### Step 2: Create a `.dockerignore`

```
.env
.venv
__pycache__
*.pyc
.git
*.md
```

### Step 3: Build and run locally to verify

```bash
# Build the image
docker build -t arp-doc-extractor .

# Run with your API key injected as an environment variable
docker run -p 8501:8501 \
  -e ANTHROPIC_API_KEY=sk-ant-api03-... \
  arp-doc-extractor
```

Open `http://localhost:8501` to confirm it works.

### Step 4: Deploy to a VPS

```bash
# On your local machine: save and transfer the image
docker save arp-doc-extractor | gzip > arp-doc-extractor.tar.gz
scp arp-doc-extractor.tar.gz user@your-server-ip:/opt/arp/

# On the server: load and run
ssh user@your-server-ip
cd /opt/arp
docker load < arp-doc-extractor.tar.gz
docker run -d \
  --name arp-doc-extractor \
  --restart unless-stopped \
  -p 8501:8501 \
  -e ANTHROPIC_API_KEY=sk-ant-api03-... \
  arp-doc-extractor
```

> For production, put **Nginx** in front as a reverse proxy on port 443 with an SSL certificate (use Certbot). Expose port 80/443 publicly; Nginx forwards to the container on 8501 internally.

### Step 5: (Optional) Docker Compose

Create `docker-compose.yml` for easier management:

```yaml
version: "3.9"
services:
  arp-extractor:
    build: .
    ports:
      - "8501:8501"
    environment:
      - ANTHROPIC_API_KEY=${ANTHROPIC_API_KEY}
    restart: unless-stopped
```

Run with:

```bash
# .env in the same directory is read automatically by docker compose
docker compose up -d
```

---

## Troubleshooting

### `ANTHROPIC_API_KEY is not set`

The app checks for this key at startup and stops with an error banner. Fix:

```bash
export ANTHROPIC_API_KEY=sk-ant-api03-...
# then re-run: uv run streamlit run app.py
```

### `ModuleNotFoundError: No module named 'fitz'`

PyMuPDF is not installed. Run:

```bash
uv add pymupdf
# or: pip install pymupdf
```

### `ModuleNotFoundError: No module named 'production_document_field_extractor'`

You are running `streamlit run app.py` from the wrong directory. Always run from the project root (the folder containing `app.py` and `pyproject.toml`):

```bash
cd /path/to/ARPScraper
uv run streamlit run app.py
```

### PDF preview is blank or fails

- Make sure PyMuPDF is installed (`uv add pymupdf`)
- On Linux/Docker: verify the `libmupdf-dev` system package is installed
- The preview only renders page 1. Multi-page PDFs are supported for preview but the agent processes page 1 only

### Extraction takes very long or times out

- Claude Sonnet 4 vision typically takes 30–90 seconds per document
- If it consistently exceeds 3 minutes, check the Anthropic API status at status.anthropic.com
- Verify your API key has access to `claude-sonnet-4-20250514`

### Agent returns malformed JSON

The app handles this gracefully and shows the raw text output instead. Common causes:

- The document image quality is too low for the model to read
- The document is not a standard ID (e.g., a business card or receipt was uploaded)
- The model returned a partial response — try uploading a higher-resolution scan

### `litellm` version conflict

The project pins `litellm<=1.82.6`. If you see dependency errors:

```bash
uv sync --reinstall
```

### On Streamlit Cloud: `No module named 'crewai'`

Ensure `requirements.txt` exists in the repo root and was committed. Re-generate it if needed:

```bash
uv pip compile pyproject.toml -o requirements.txt
git add requirements.txt && git commit -m "Regen requirements.txt" && git push
```

---

## Quick Reference

```bash
# Install everything
uv sync && uv add streamlit pymupdf

# Run locally
uv run streamlit run app.py

# Build Docker image
docker build -t arp-doc-extractor .

# Run Docker container
docker run -p 8501:8501 -e ANTHROPIC_API_KEY=<key> arp-doc-extractor

# Deploy with Docker Compose
docker compose up -d
```
