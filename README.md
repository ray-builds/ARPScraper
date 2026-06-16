# ARPScraper

ARPScraper is a modern Streamlit + CrewAI application for extracting structured fields from identity documents such as passports, driver's licenses, and national IDs. The app features a streamlined navy blue interface designed for secure, production-ready document processing.

This repository is now set up for the next step beyond a demo:
- `ARPScraper` branding in the web app
- optional Streamlit OIDC login gate
- account-scoped Anthropic/OpenAI API key storage from the UI
- quieter CrewAI runtime for sensitive documents
- safer hosted defaults for file handling
- Docker and Cloud Run deployment scaffolding

## What Changed For Productization

- Login can be enforced with `APP_REQUIRE_LOGIN=true`.
- Authenticated users can be restricted with `ALLOWED_EMAILS`.
- Users can save their own Anthropic or OpenAI API keys in the app UI; saved keys are encrypted locally and scoped to the signed-in account.
- Uploaded files are written to a temp file only for processing and deleted after each extraction attempt.
- Remote URL processing is disabled by default through `ALLOW_REMOTE_DOCUMENT_URLS=false`.
- CrewAI verbose logging is disabled in production-facing code.

## Current Stack

- Streamlit `1.56.0`
- CrewAI `1.13.0`
- Anthropic and OpenAI provider support via `crewai.LLM`

Note: PyPI is newer than the pinned CrewAI version in this repo. The code changes here were kept compatible with the installed `1.13.0` environment instead of forcing an upgrade.

## Local Run

1. Install dependencies:

```bash
uv sync
```

2. Copy the example secrets file if you want auth locally:

```bash
copy .streamlit\secrets.toml.example .streamlit\secrets.toml
```

3. Set at least one provider key in `.env` or `.streamlit/secrets.toml`, or save a provider key from the app's Account API keys panel after launch.

4. Run the app:

```bash
uv run streamlit run app.py
```

If you want local development without login, set:

```toml
APP_REQUIRE_LOGIN = false
```

## Auth Configuration

The app supports Streamlit's built-in OIDC auth flow with `st.login()`, `st.user`, and `st.logout()`.

Put these values in `.streamlit/secrets.toml` locally or your hosted secret store:

```toml
LLM_PROVIDER = "anthropic"
ANTHROPIC_API_KEY = "replace-me"
OPENAI_API_KEY = "replace-me-if-using-openai"
ANTHROPIC_MODEL = "anthropic/claude-sonnet-4-20250514"
OPENAI_MODEL = "openai/gpt-4o"
ACCOUNT_KEY_ENCRYPTION_SECRET = "replace-with-a-long-random-secret"
ENABLE_ACCOUNT_KEY_STORAGE = true
APP_REQUIRE_LOGIN = true
ALLOWED_EMAILS = "you@example.com,teammate@example.com"
MAX_UPLOAD_MB = 15
ALLOW_REMOTE_DOCUMENT_URLS = false

[auth]
redirect_uri = "http://localhost:8501/oauth2callback"
cookie_secret = "replace-with-a-long-random-secret"
client_id = "replace-me"
client_secret = "replace-me"
server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"
```

Notes:
- `APP_REQUIRE_LOGIN=true` forces authentication before upload/extraction.
- `ALLOWED_EMAILS` is optional but strongly recommended for a private beta.
- `ACCOUNT_KEY_ENCRYPTION_SECRET` protects user-saved provider keys. Use a stable secret in production so saved keys remain decryptable across restarts.
- `redirect_uri` must exactly match the URI configured in your identity provider.
- For Cloud Run, switch the redirect URI to your real HTTPS domain.

## Cloud Run Deployment

### Option A: Use the included PowerShell helper

Update the defaults in `deploy-cloud-run.ps1` or pass parameters explicitly:

```powershell
.\deploy-cloud-run.ps1 `
  -ProjectId "your-gcp-project-id" `
  -Region "us-central1" `
  -ServiceName "arpscraper" `
  -Repository "arpscraper" `
  -LlmProvider "anthropic" `
  -AnthropicSecretName "anthropic-api-key"
```

The script:
- builds the container with Cloud Build
- pushes to Artifact Registry
- deploys to Cloud Run
- injects the selected provider secret from Secret Manager

### Option B: Manual deploy

1. Create an Artifact Registry repository.
2. Create a Secret Manager secret for the provider you plan to use: `ANTHROPIC_API_KEY` or `OPENAI_API_KEY`.
3. Build and deploy:

```bash
gcloud auth configure-docker us-central1-docker.pkg.dev

gcloud builds submit \
  --tag us-central1-docker.pkg.dev/PROJECT_ID/arpscraper/arpscraper:latest

gcloud run deploy arpscraper \
  --image us-central1-docker.pkg.dev/PROJECT_ID/arpscraper/arpscraper:latest \
  --region us-central1 \
  --platform managed \
  --allow-unauthenticated \
  --update-env-vars APP_REQUIRE_LOGIN=true,MAX_UPLOAD_MB=15,ALLOW_REMOTE_DOCUMENT_URLS=false,LLM_PROVIDER=anthropic \
  --update-secrets ANTHROPIC_API_KEY=anthropic-api-key:latest
```

Then add your auth-related settings and OIDC credentials in Cloud Run environment variables or mounted secrets.

## Docker

Build locally:

```bash
docker build -t arpscraper .
```

Run locally:

```bash
docker run -p 8080:8080 \
  -e LLM_PROVIDER=anthropic \
  -e ANTHROPIC_API_KEY=your-key \
  -e APP_REQUIRE_LOGIN=false \
  arpscraper
```

Open `http://localhost:8080`.

## Secrets And Environment Variables

| Variable | Required | Purpose |
|----------|----------|---------|
| `LLM_PROVIDER` | Recommended | Default provider used to seed the session switch |
| `ANTHROPIC_API_KEY` | One provider key required | Anthropic access |
| `OPENAI_API_KEY` | One provider key required | OpenAI access |
| `ANTHROPIC_MODEL` | Optional | Override Anthropic model |
| `OPENAI_MODEL` | Optional | Override OpenAI model |
| `ENABLE_ACCOUNT_KEY_STORAGE` | Optional | Enables encrypted account-scoped API key storage from the UI |
| `ACCOUNT_KEY_ENCRYPTION_SECRET` | Recommended when storage is enabled | Stable secret used to encrypt saved user provider keys |
| `ACCOUNT_KEY_DB_PATH` | Optional | SQLite path for encrypted account API keys, default `.streamlit/account_api_keys.db` |
| `APP_REQUIRE_LOGIN` | Recommended | Forces authentication before use |
| `ALLOWED_EMAILS` | Recommended | Optional allow-list for private deployments |
| `MAX_UPLOAD_MB` | Recommended | Upload size guardrail |
| `ALLOW_REMOTE_DOCUMENT_URLS` | Recommended | Keep `false` for hosted product use |

## Security Notes

- Do not commit `.env` or `.streamlit/secrets.toml`.
- Do not commit `.streamlit/account_api_keys.db`; it contains encrypted user provider keys.
- Set `APP_REQUIRE_LOGIN=true` before enabling account key storage for multiple users.
- Keep `ALLOW_REMOTE_DOCUMENT_URLS=false` unless you explicitly need remote fetches.
- Use a private beta allow-list before making the app broadly available.
- Do not re-enable verbose CrewAI logging for production traffic that contains PII.
- Add a privacy policy and retention policy before public launch.

## Recommended Next Product Steps

1. Add a database-backed audit trail with request IDs, user emails, timing, and success/failure only.
2. Add explicit consent text before upload.
3. Add rate limiting in front of the app if it will be internet-facing.
4. Move from email allow-list to real tenant/user-role authorization when the product grows.
5. Add a custom domain and monitoring alerts before external release.
