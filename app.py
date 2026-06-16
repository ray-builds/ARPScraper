"""
ARPScraper
Streamlit UI wrapping the CrewAI arch.

Run with:
    streamlit run app.py
"""

import atexit
import ast
import base64
import hashlib
import html
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

import streamlit as st
from cryptography.fernet import Fernet, InvalidToken

# Make the CrewAI package importable from the project root.
_SRC = str(Path(__file__).parent / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from production_document_field_extractor.crew import (
    DEFAULT_MODELS,
    ProductionDocumentFieldExtractorCrew,
    normalize_provider,
    resolve_llm_settings,
)

APP_NAME = "ARPScraper"
PROVIDER_LABELS = {
    "anthropic": "Anthropic",
    "openai": "OpenAI",
}
FIELD_LABELS = {
    "document_type": "Document Type",
    "full_name": "Full Name",
    "date_of_birth": "Date of Birth",
    "document_number": "Document Number",
    "expiry_date": "Expiry Date",
    "place_of_birth": "Place of Birth",
    "place_of_issuance": "Place of Issuance",
    "address": "Address",
}
KNOWN_SAMPLE_PAYLOADS = (
    {
        "document_type": "drivers_license",
        "full_name": "jane smith",
        "date_of_birth": "1985-03-22",
        "document_number": "dl123456789",
        "expiry_date": "2027-03-22",
        "place_of_birth": "los angeles, ca, usa",
        "place_of_issuance": "california dmv",
        "address": "456 oak avenue, los angeles, ca 90210",
    },
    {
        "document_type": "passport",
        "full_name": "john doe",
        "date_of_birth": "1990-05-15",
        "document_number": "p12345678",
        "expiry_date": "2030-12-31",
        "place_of_birth": "new york, ny, usa",
        "place_of_issuance": "us department of state",
        "address": "123 elm street, new york, ny 10001",
    },
)
HIGH_RISK_SAMPLE_TOKENS = {
    "jane smith",
    "john doe",
    "dl123456789",
    "p12345678",
    "california dmv",
    "us department of state",
    "456 oak avenue",
    "123 elm street",
}
AUTH_SECRET_KEYS = (
    "redirect_uri",
    "cookie_secret",
    "client_id",
    "client_secret",
    "server_metadata_url",
)
CREDENTIAL_DB_SCHEMA = """
CREATE TABLE IF NOT EXISTS account_api_keys (
    account_hash TEXT NOT NULL,
    provider TEXT NOT NULL,
    encrypted_key TEXT NOT NULL,
    key_hint TEXT NOT NULL,
    updated_at REAL NOT NULL,
    PRIMARY KEY (account_hash, provider)
)
"""


st.set_page_config(
    page_title=APP_NAME,
    page_icon="A",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
    :root {
        --bg-top: #0f172a;
        --bg-bottom: #1a2851;
        --panel: rgba(30, 41, 82, 0.92);
        --panel-strong: rgba(45, 61, 120, 0.95);
        --ink: #e2e8f0;
        --muted: #94a3b8;
        --accent: #3b82f6;
        --accent-deep: #1e40af;
        --line: rgba(51, 65, 147, 0.12);
        --shadow: 0 18px 50px rgba(10, 15, 35, 0.25);
        --success: #10b981;
        --danger: #ef4444;
    }

    html, body, [data-testid="stAppViewContainer"] {
        background:
            radial-gradient(circle at top left, rgba(59, 130, 246, 0.1), transparent 28%),
            radial-gradient(circle at top right, rgba(30, 64, 175, 0.12), transparent 24%),
            linear-gradient(180deg, var(--bg-top) 0%, var(--bg-bottom) 100%);
        color: var(--ink);
        font-family: "Trebuchet MS", "Segoe UI", sans-serif;
    }

    [data-testid="stHeader"] {
        background: rgba(15, 23, 42, 0.78);
        backdrop-filter: blur(12px);
        border-bottom: 1px solid rgba(51, 65, 147, 0.2);
    }

    .block-container {
        max-width: 1180px;
        padding-top: 0.45rem;
        padding-bottom: 2.25rem;
    }

    h1, h2, h3 {
        font-family: Georgia, "Times New Roman", serif;
        color: var(--ink);
        letter-spacing: -0.02em;
    }

    .hero,
    .shell,
    .auth-card {
        background:
            linear-gradient(135deg, rgba(45, 61, 120, 0.88), rgba(30, 41, 82, 0.9));
        border: 1px solid rgba(51, 65, 147, 0.3);
        border-radius: 24px;
        box-shadow: var(--shadow);
    }

    .hero {
        overflow: hidden;
        padding: 1rem 1.15rem;
        margin-bottom: 0.65rem;
    }

    .hero-grid {
        display: grid;
        grid-template-columns: minmax(0, 1.65fr) minmax(240px, 0.7fr);
        gap: 0.8rem;
        align-items: start;
    }

    .hero-kicker {
        display: inline-block;
        padding: 0.35rem 0.7rem;
        border-radius: 999px;
        background: rgba(59, 130, 246, 0.15);
        color: #60a5fa;
        font-size: 0.76rem;
        font-weight: 700;
        letter-spacing: 0.08em;
        text-transform: uppercase;
    }

    .hero-title {
        margin: 0.55rem 0 0.2rem;
        font-size: clamp(1.5rem, 3vw, 2.25rem);
        line-height: 1.02;
    }

    .hero-copy {
        max-width: 760px;
        color: var(--muted);
        line-height: 1.45;
        margin: 0;
    }

    .hero-side {
        background: rgba(45, 61, 120, 0.74);
        border: 1px solid rgba(51, 65, 147, 0.3);
        border-radius: 18px;
        padding: 0.85rem 0.95rem;
    }

    .hero-side h3 {
        margin: 0 0 0.35rem;
        font-size: 1rem;
    }

    .hero-side p,
    .shell-copy,
    .auth-copy,
    .placeholder-card {
        color: var(--muted);
        line-height: 1.58;
    }

    .shell {
        padding: 0.95rem 1.05rem 1rem;
        margin-bottom: 0.85rem;
    }

    .shell-title {
        font-size: 1.12rem;
        font-weight: 700;
        margin-bottom: 0.15rem;
    }

    .panel-label {
        text-transform: uppercase;
        font-size: 0.73rem;
        letter-spacing: 0.08em;
        color: #60a5fa;
        font-weight: 700;
        margin-bottom: 0.35rem;
    }

    .placeholder-card,
    .summary-banner,
    .error-card {
        padding: 0.95rem 1rem;
        border-radius: 18px;
        border: 1px solid rgba(51, 65, 147, 0.2);
        background: rgba(45, 61, 120, 0.72);
    }

    .summary-banner {
        border-color: rgba(16, 185, 129, 0.3);
        background: rgba(16, 185, 129, 0.1);
        color: #6ee7b7;
        font-weight: 600;
    }

    .error-card {
        border-color: rgba(239, 68, 68, 0.35);
        background: rgba(127, 29, 29, 0.2);
        color: #fecaca;
    }

    .error-title {
        font-size: 1rem;
        font-weight: 700;
        margin-bottom: 0.35rem;
        color: #fecaca;
    }

    .error-meta {
        color: #fca5a5;
        font-size: 0.84rem;
        margin-bottom: 0.45rem;
    }

    .error-copy {
        color: #fee2e2;
        line-height: 1.55;
        margin: 0;
    }

    .auth-card {
        max-width: 720px;
        margin: 2rem auto 0;
        padding: 1.4rem;
    }

    .auth-title {
        margin: 0 0 0.35rem;
        font-size: 1.7rem;
    }

    .auth-meta {
        margin-top: 1rem;
        padding: 0.85rem 0.95rem;
        border-radius: 16px;
        background: rgba(255, 255, 255, 0.75);
        border: 1px solid rgba(97, 70, 44, 0.1);
        color: var(--muted);
    }

    .toolbar {
        display: flex;
        justify-content: flex-end;
        gap: 0.65rem;
        align-items: center;
        margin-bottom: 0.8rem;
    }

    .toolbar-badge {
        padding: 0.42rem 0.75rem;
        border-radius: 999px;
        background: rgba(45, 61, 120, 0.74);
        border: 1px solid rgba(51, 65, 147, 0.3);
        color: #e2e8f0;
        font-size: 0.84rem;
        font-weight: 600;
    }

    .field-card {
        background: var(--panel-strong);
        border: 1px solid rgba(51, 65, 147, 0.2);
        border-radius: 18px;
        padding: 0.95rem 1rem;
        min-height: 112px;
        box-shadow: 0 10px 28px rgba(10, 15, 35, 0.15);
    }

    .field-label {
        color: var(--muted);
        font-size: 0.8rem;
        text-transform: uppercase;
        letter-spacing: 0.08em;
        margin-bottom: 0.45rem;
        font-weight: 700;
    }

    .field-value {
        color: var(--ink);
        font-size: 1rem;
        line-height: 1.45;
        font-weight: 700;
        word-break: break-word;
    }

    div[data-testid="stFileUploader"] {
        background: rgba(45, 61, 120, 0.62);
        border: 1.5px dashed rgba(59, 130, 246, 0.4);
        border-radius: 20px;
        padding: 0.95rem;
        min-height: 260px;
        display: flex;
        align-items: center;
    }

    div[data-testid="stFileUploader"] section,
    div[data-testid="stFileUploaderDropzone"] {
        min-height: 220px;
    }

    div[data-testid="stFileUploader"] small {
        color: var(--muted);
    }

    div[data-testid="stRadio"] label {
        font-weight: 600;
    }

    div[data-testid="stMetric"] {
        background: rgba(45, 61, 120, 0.72);
        border: 1px solid rgba(51, 65, 147, 0.2);
        border-radius: 18px;
        padding: 0.85rem 0.95rem;
        min-height: 104px;
        box-shadow: 0 10px 28px rgba(10, 15, 35, 0.15);
    }

    label[data-testid="stMetricLabel"] {
        color: var(--muted) !important;
        font-weight: 700 !important;
        text-transform: uppercase;
        letter-spacing: 0.06em;
    }

    [data-testid="stMetricValue"] {
        font-size: 1.02rem !important;
        color: var(--ink);
        font-weight: 700;
    }

    [data-testid="stExpander"] {
        border: 1px solid rgba(51, 65, 147, 0.3);
        border-radius: 18px;
        background: rgba(45, 61, 120, 0.76);
    }

    button[kind="primary"] {
        background: linear-gradient(135deg, #3b82f6 0%, #1e40af 100%);
        color: #fff;
        border: none;
        border-radius: 16px;
        font-weight: 700;
        min-height: 3rem;
        box-shadow: 0 14px 30px rgba(59, 130, 246, 0.3);
        transition: all 0.3s ease;
    }

    button[kind="primary"]:hover {
        background: linear-gradient(135deg, #2563eb 0%, #1e3a8a 100%);
        box-shadow: 0 18px 40px rgba(59, 130, 246, 0.4);
    }

    button[kind="secondary"] {
        border-radius: 16px;
        background: rgba(45, 61, 120, 0.6);
        border: 1px solid rgba(51, 65, 147, 0.3);
        color: #e2e8f0;
    }

    button[kind="secondary"]:hover {
        background: rgba(45, 61, 120, 0.8);
        border-color: rgba(51, 65, 147, 0.5);
    }

    @media (max-width: 900px) {
        .hero-grid {
            grid-template-columns: 1fr;
        }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def _secret(name: str, default=None):
    """Read a top-level Streamlit secret without failing if it is absent."""
    try:
        return st.secrets.get(name, default)
    except Exception:
        return default


def _auth_secret(name: str, default=None):
    """Read nested auth secrets without raising when auth is not configured."""
    try:
        auth_section = st.secrets.get("auth", {})
        if isinstance(auth_section, dict):
            return auth_section.get(name, default)
    except Exception:
        pass
    return default


def _flag(name: str, default: bool = False) -> bool:
    """Parse boolean settings from env vars or Streamlit secrets."""
    raw = os.getenv(name)
    if raw is None:
        raw = _secret(name, None)
    if raw is None:
        return default
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


def _text_setting(name: str, default: str = "") -> str:
    """Read string settings from env vars or Streamlit secrets."""
    return str(os.getenv(name) or _secret(name, default) or default).strip()


def _credential_db_path() -> Path:
    """Return the local encrypted account-key database path."""
    raw_path = _text_setting("ACCOUNT_KEY_DB_PATH", ".streamlit/account_api_keys.db")
    db_path = Path(raw_path)
    if not db_path.is_absolute():
        db_path = Path(__file__).parent / db_path
    return db_path


def _credential_secret_material() -> str:
    """Return stable secret material used to encrypt stored account keys."""
    configured_secret = _text_setting("ACCOUNT_KEY_ENCRYPTION_SECRET")
    if configured_secret:
        return configured_secret
    auth_cookie_secret = str(_auth_secret("cookie_secret", "") or "").strip()
    if auth_cookie_secret:
        return auth_cookie_secret
    return f"{Path(__file__).resolve()}:{os.getenv('USERNAME') or os.getenv('USER') or 'local'}"


def _credential_cipher() -> Fernet:
    """Build a Fernet cipher from the configured app secret."""
    digest = hashlib.sha256(_credential_secret_material().encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _account_hash(account_id: str) -> str:
    """Hash account ids so the credential database does not need plaintext emails."""
    return hashlib.sha256(account_id.strip().lower().encode("utf-8")).hexdigest()


def _mask_api_key(api_key: str) -> str:
    """Return a short display hint for a saved provider key."""
    clean_key = api_key.strip()
    if len(clean_key) <= 8:
        return "*" * len(clean_key)
    return f"{clean_key[:4]}...{clean_key[-4:]}"


def _account_identity() -> tuple[str, str, bool]:
    """Resolve the current account id, display label, and login state."""
    user = getattr(st, "user", None)
    if user is not None and getattr(user, "is_logged_in", False):
        email = str(getattr(user, "email", "") or "").strip().lower()
        subject = str(getattr(user, "sub", "") or "").strip()
        account_id = email or subject
        if account_id:
            return account_id, email or "authenticated account", True
    return "local-profile", "local profile", False


def _account_key_store_enabled() -> bool:
    """Account key storage can be disabled for locked-down deployments."""
    return _flag("ENABLE_ACCOUNT_KEY_STORAGE", True)


def _ensure_credential_store() -> None:
    """Create the encrypted account-key store if needed."""
    db_path = _credential_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(CREDENTIAL_DB_SCHEMA)


def _load_account_api_key(account_id: str, provider: str) -> tuple[str, str]:
    """Load a saved account API key and display hint for a provider."""
    if not _account_key_store_enabled():
        return "", ""

    try:
        _ensure_credential_store()
        with sqlite3.connect(_credential_db_path()) as conn:
            row = conn.execute(
                """
                SELECT encrypted_key, key_hint
                FROM account_api_keys
                WHERE account_hash = ? AND provider = ?
                """,
                (_account_hash(account_id), normalize_provider(provider)),
            ).fetchone()
    except sqlite3.Error:
        return "", ""

    if not row:
        return "", ""

    encrypted_key, key_hint = row
    try:
        api_key = _credential_cipher().decrypt(str(encrypted_key).encode("utf-8")).decode("utf-8")
    except (InvalidToken, ValueError):
        return "", ""
    return api_key, str(key_hint or "")


def _save_account_api_key(account_id: str, provider: str, api_key: str) -> None:
    """Encrypt and save a provider API key for the current account."""
    clean_key = api_key.strip()
    if not clean_key:
        return

    _ensure_credential_store()
    encrypted_key = _credential_cipher().encrypt(clean_key.encode("utf-8")).decode("utf-8")
    with sqlite3.connect(_credential_db_path()) as conn:
        conn.execute(
            """
            INSERT INTO account_api_keys (account_hash, provider, encrypted_key, key_hint, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(account_hash, provider)
            DO UPDATE SET
                encrypted_key = excluded.encrypted_key,
                key_hint = excluded.key_hint,
                updated_at = excluded.updated_at
            """,
            (
                _account_hash(account_id),
                normalize_provider(provider),
                encrypted_key,
                _mask_api_key(clean_key),
                time.time(),
            ),
        )


def _delete_account_api_key(account_id: str, provider: str) -> None:
    """Delete a saved provider API key for the current account."""
    if not _account_key_store_enabled():
        return

    try:
        _ensure_credential_store()
        with sqlite3.connect(_credential_db_path()) as conn:
            conn.execute(
                """
                DELETE FROM account_api_keys
                WHERE account_hash = ? AND provider = ?
                """,
                (_account_hash(account_id), normalize_provider(provider)),
            )
    except sqlite3.Error:
        return


def _provider_setting() -> str:
    """Return the configured default provider with a safe fallback."""
    return normalize_provider(_text_setting("LLM_PROVIDER", "anthropic"))


def _provider_key_name(provider: str) -> str:
    """Map provider identifiers to the required API key variable."""
    return "ANTHROPIC_API_KEY" if provider == "anthropic" else "OPENAI_API_KEY"


def _deployment_provider_api_key(provider: str) -> str:
    """Read the selected provider API key from env or Streamlit secrets."""
    return _text_setting(_provider_key_name(provider))


def _provider_api_key(provider: str, account_id: str) -> str:
    """Prefer the current account's saved key, falling back to deployment secrets."""
    account_api_key, _ = _load_account_api_key(account_id, provider)
    return account_api_key or _deployment_provider_api_key(provider)


def _provider_key_source(provider: str, account_id: str) -> tuple[str, str]:
    """Return the active key source and masked hint for the selected provider."""
    account_api_key, account_hint = _load_account_api_key(account_id, provider)
    if account_api_key:
        return "account", account_hint
    deployment_key = _deployment_provider_api_key(provider)
    if deployment_key:
        return "deployment", _mask_api_key(deployment_key)
    return "missing", ""


def _selected_provider() -> str:
    """Persist the provider choice for the current Streamlit session."""
    if "llm_provider" not in st.session_state:
        st.session_state.llm_provider = _provider_setting()
    st.session_state.llm_provider = normalize_provider(st.session_state.llm_provider)
    return st.session_state.llm_provider


def _list_setting(name: str) -> list[str]:
    """Read comma-separated string settings from env vars or Streamlit secrets."""
    raw = os.getenv(name)
    if raw is None:
        raw = _secret(name, "")
    if not raw:
        return []
    return [item.strip().lower() for item in str(raw).split(",") if item.strip()]


def _int_setting(name: str, default: int) -> int:
    """Read integer settings with a safe fallback."""
    raw = _text_setting(name, str(default))
    try:
        return int(raw)
    except ValueError:
        return default


def _auth_is_configured() -> bool:
    """Check whether the Streamlit auth block looks complete."""
    return all(_auth_secret(key) for key in AUTH_SECRET_KEYS)


def _cleanup_temp(path: str) -> None:
    """Remove a temp file silently."""
    try:
        if path and os.path.exists(path):
            os.unlink(path)
    except OSError:
        pass


def _save_upload_to_temp(file) -> str:
    """Write an uploaded file to a NamedTemporaryFile and return its path."""
    suffix = Path(file.name).suffix.lower()
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    tmp.write(file.getvalue())
    tmp.close()
    atexit.register(_cleanup_temp, tmp.name)
    return tmp.name


def _clear_temp_file() -> None:
    """Delete the current temp file and clear the cached path."""
    _cleanup_temp(st.session_state.get("tmp_path", ""))
    st.session_state.tmp_path = ""


def _ensure_temp_file(uploaded_file) -> str:
    """Create or refresh the temp file backing the current upload."""
    fingerprint = f"{uploaded_file.name}_{uploaded_file.size}"
    tmp_path = st.session_state.get("tmp_path", "")

    if (
        st.session_state.get("file_fingerprint") != fingerprint
        or not tmp_path
        or not os.path.exists(tmp_path)
    ):
        _clear_temp_file()
        st.session_state.tmp_path = _save_upload_to_temp(uploaded_file)
        st.session_state.file_fingerprint = fingerprint
        st.session_state.extraction_result = None

    return st.session_state.tmp_path


def _parse_crew_output(raw: str) -> dict | None:
    """Extract a JSON object from the crew's raw string output."""
    text = raw.strip()

    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1).strip()

    brace = re.search(r"\{[\s\S]*\}", text)
    if brace:
        text = brace.group(0)

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


def _normalize_field_value(value) -> str:
    """Normalize output values for guardrail comparisons."""
    if value is None:
        return ""
    return str(value).strip().lower()


def _validate_extraction_output(data: dict, raw: str) -> dict:
    """Reject canned or weakly grounded payloads before showing success."""
    normalized = {
        key: _normalize_field_value(data.get(key))
        for key in FIELD_LABELS
    }
    raw_lower = raw.lower()

    for sample_payload in KNOWN_SAMPLE_PAYLOADS:
        if all(normalized.get(key, "") == value for key, value in sample_payload.items()):
            return {
                "ok": False,
                "title": "Extraction could not be verified",
                "message": (
                    "The extraction result exactly matched a known demo payload, so it was rejected."
                ),
                "raw": raw,
            }

    matched_tokens = {
        token for token in HIGH_RISK_SAMPLE_TOKENS
        if token in raw_lower or token in normalized.values()
    }
    populated_fields = sum(1 for value in normalized.values() if value)

    if len(matched_tokens) >= 2:
        return {
            "ok": False,
            "title": "Extraction could not be verified",
            "message": (
                "The extraction result contained multiple high-risk sample values and was rejected."
            ),
            "raw": raw,
        }

    if populated_fields == len(FIELD_LABELS) and matched_tokens:
        return {
            "ok": False,
            "title": "Extraction could not be verified",
            "message": (
                "The extraction result looked fully populated but included suspicious sample-like values."
            ),
            "raw": raw,
        }

    return {"ok": True}


def _extract_provider_error_details(raw_message: str) -> tuple[str, str]:
    """Pull a cleaner message and request id out of provider exception text."""
    request_id_match = re.search(r"(req_[A-Za-z0-9]+)", raw_message)
    request_id = request_id_match.group(1) if request_id_match else ""

    payload_match = re.search(r"(\{.*\})", raw_message)
    if not payload_match:
        return raw_message.strip(), request_id

    try:
        payload = ast.literal_eval(payload_match.group(1))
        error_block = payload.get("error", {}) if isinstance(payload, dict) else {}
        clean_message = str(error_block.get("message") or raw_message).strip()
        request_id = str(payload.get("request_id") or request_id).strip()
        return clean_message, request_id
    except (ValueError, SyntaxError):
        return raw_message.strip(), request_id


def _format_extraction_error(exc: Exception, provider: str, openai_available: bool) -> dict:
    """Convert provider/API failures into a structured, actionable UI payload."""
    raw_message = str(exc).strip()
    clean_message, request_id = _extract_provider_error_details(raw_message)
    lowered = clean_message.lower()
    provider_label = PROVIDER_LABELS.get(provider, provider.title())

    payload = {
        "title": f"{provider_label} request failed",
        "message": clean_message,
        "request_id": request_id,
        "show_switch_hint": False,
        "raw": raw_message,
    }

    if provider == "anthropic" and (
        "credit balance is too low" in lowered or "plans & billing" in lowered
    ):
        payload["message"] = (
            "The selected Anthropic account does not have enough credits for this request."
        )
        payload["show_switch_hint"] = openai_available
        return payload

    if "invalid x-api-key" in lowered or "authentication" in lowered or "unauthorized" in lowered:
        payload["message"] = (
            f"{provider_label} rejected the API credentials. Check the saved account key or deployment secret."
        )
        return payload

    if "rate limit" in lowered or "too many requests" in lowered:
        payload["message"] = (
            f"{provider_label} rate-limited the request. Wait a moment and try again."
        )
        return payload

    return payload


def _render_extraction_error(error_state: dict) -> None:
    """Render extraction failures as a styled status card."""
    request_id = html.escape(str(error_state.get("request_id") or ""))
    provider_label = html.escape(str(error_state.get("provider_label") or "Selected provider"))
    model = html.escape(str(error_state.get("model") or "unknown"))
    message = html.escape(str(error_state.get("message") or "The extraction request failed."))
    title = html.escape(str(error_state.get("title") or "Extraction failed"))

    meta_parts = [provider_label, f"Model: {model}"]
    if request_id:
        meta_parts.append(f"Request ID: {request_id}")

    switch_hint = ""
    if error_state.get("show_switch_hint"):
        switch_hint = (
            "<p class='error-copy' style='margin-top:0.55rem;'>"
            "OpenAI is configured in this app, so you can switch providers above and try the same document again."
            "</p>"
        )

    st.markdown(
        f"""
        <div class="error-card">
            <div class="error-title">{title}</div>
            <div class="error-meta">{' | '.join(meta_parts)}</div>
            <p class="error-copy">{message}</p>
            {switch_hint}
        </div>
        """,
        unsafe_allow_html=True,
    )

    raw_message = str(error_state.get("raw") or "").strip()
    if raw_message and raw_message != str(error_state.get("message") or "").strip():
        with st.expander("Technical details"):
            st.code(raw_message, language="text")


def _format_size(num_bytes: int) -> str:
    """Render uploaded file size in a compact human-readable format."""
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


def _render_hero() -> None:
    st.markdown(
        f"""
        <section class="hero">
            <div class="hero-grid">
                <div>
                    <span class="hero-kicker">Secure Document Extraction</span>
                    <h1 class="hero-title">{APP_NAME}</h1>
                    <p class="hero-copy">
                        Upload a passport, driver's license, or national ID and review
                        extracted fields in a streamlined workspace built for fast handoff from upload to result.
                    </p>
                </div>
            </div>
        </section>
        """,
        unsafe_allow_html=True,
    )


def _render_auth_gate() -> None:
    """Require login and optional email allow-list when configured."""
    require_login = _flag("APP_REQUIRE_LOGIN", False)
    auth_configured = _auth_is_configured()

    if not require_login:
        return

    if not auth_configured:
        st.error(
            "Login is required for this deployment, but Streamlit auth is not configured. "
            "Set the OIDC values in `.streamlit/secrets.toml` or your hosting secrets."
        )
        st.stop()

    user = st.user
    if not user.is_logged_in:
        st.markdown(
            """
            <section class="auth-card">
                <div class="panel-label">Protected Access</div>
                <h2 class="auth-title">Sign in to use ARPScraper</h2>
                <p class="auth-copy">
                    This deployment requires authentication before users can upload or process identity documents.
                </p>
                <div class="auth-meta">
                    OIDC is enabled. Use your approved account to continue.
                </div>
            </section>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Sign in", type="primary", width='stretch'):
            st.login()
        st.stop()

    allowed_emails = _list_setting("ALLOWED_EMAILS")
    user_email = str(getattr(user, "email", "") or "").strip().lower()
    if allowed_emails and user_email not in allowed_emails:
        st.error("Your account is authenticated, but it is not authorized for this deployment.")
        if st.button("Sign out", width='stretch'):
            st.logout()
        st.stop()

    toolbar_col, logout_col = st.columns([0.8, 0.2], gap="small")
    with toolbar_col:
        safe_email = html.escape(user_email or "authenticated user")
        st.markdown(
            f'<div class="toolbar"><span class="toolbar-badge">Signed in as {safe_email}</span></div>',
            unsafe_allow_html=True,
        )
    with logout_col:
        if st.button("Log out", width='stretch'):
            st.logout()


def _render_account_key_settings(account_id: str, account_label: str, is_logged_in: bool) -> None:
    """Render account-scoped provider API key controls."""
    if not _account_key_store_enabled():
        st.info("Account API key storage is disabled for this deployment.")
        return

    safe_account_label = html.escape(account_label)
    scope_copy = (
        f"Keys are encrypted locally and saved for {safe_account_label}."
        if is_logged_in
        else "Login is not enabled, so saved keys are attached to this local app profile."
    )

    with st.expander("Account API keys", expanded=False):
        st.caption(scope_copy)
        provider_tabs = st.tabs([PROVIDER_LABELS["anthropic"], PROVIDER_LABELS["openai"]])
        for tab, provider in zip(provider_tabs, PROVIDER_LABELS, strict=True):
            with tab:
                provider_label = PROVIDER_LABELS[provider]
                key_source, key_hint = _provider_key_source(provider, account_id)
                if key_source == "account":
                    st.success(f"{provider_label} is using saved account key `{key_hint}`.")
                elif key_source == "deployment":
                    st.info(f"{provider_label} is using deployment key `{key_hint}` until you save your own.")
                else:
                    st.warning(f"{provider_label} has no key yet.")

                input_key = f"{provider}_account_api_key_input"
                entered_key = st.text_input(
                    f"{provider_label} API key",
                    type="password",
                    key=input_key,
                    placeholder=f"Paste your {provider_label} API key",
                )
                save_col, clear_col = st.columns(2, gap="small")
                with save_col:
                    if st.button(f"Save {provider_label} key", key=f"save_{provider}_key", width='stretch'):
                        if entered_key.strip():
                            _save_account_api_key(account_id, provider, entered_key)
                            st.session_state.extraction_result = None
                            st.success(f"Saved {provider_label} key for this account.")
                            st.rerun()
                        else:
                            st.error("Paste a key before saving.")
                with clear_col:
                    if st.button(f"Clear {provider_label} key", key=f"clear_{provider}_key", width='stretch'):
                        _delete_account_api_key(account_id, provider)
                        st.session_state.extraction_result = None
                        st.success(f"Cleared saved {provider_label} key.")
                        st.rerun()


def _render_empty_state() -> None:
    st.markdown(
        """
        <div class="shell">
            <div class="shell-title">Start with a document</div>
            <div class="shell-copy">
                Upload a supported image or PDF to unlock the preview and extraction panels.
            </div>
            <div class="placeholder-card">
                Supported formats: PNG, JPG, JPEG, PDF. For production use, keep uploads under the configured file-size limit.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_field_cards(data: dict) -> None:
    field_items = list(FIELD_LABELS.items())
    for index in range(0, len(field_items), 2):
        col1, col2 = st.columns(2, gap="medium")
        key1, label1 = field_items[index]
        value1 = html.escape(str(data.get(key1) or "-"))
        col1.markdown(
            f"""
            <div class="field-card">
                <div class="field-label">{html.escape(label1)}</div>
                <div class="field-value">{value1}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if index + 1 < len(field_items):
            key2, label2 = field_items[index + 1]
            value2 = html.escape(str(data.get(key2) or "-"))
            col2.markdown(
                f"""
                <div class="field-card">
                    <div class="field-label">{html.escape(label2)}</div>
                    <div class="field-value">{value2}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )


def _render_pdf_preview(uploaded_bytes: bytes, filename: str) -> None:
    """Preview the first page of an uploaded PDF directly from bytes."""
    try:
        import fitz  # pymupdf

        doc = fitz.open(stream=uploaded_bytes, filetype="pdf")
        page_count = len(doc)
        pix = doc[0].get_pixmap(dpi=150)
        img_bytes = pix.tobytes("png")
        doc.close()

        st.image(
            img_bytes,
            caption=f"{filename} | Page 1 of {page_count}",
            width='stretch',
        )
        if page_count > 1:
            st.info(f"This PDF has {page_count} pages. The agent processes page 1 only.")
    except ImportError:
        st.warning("PyMuPDF is not installed, so PDF preview is unavailable. Install it with `pip install pymupdf`.")
    except Exception as exc:
        st.error(f"PDF preview error: {exc}")


_render_hero()
_render_auth_gate()

account_id, account_label, is_logged_in = _account_identity()
anthropic_api_key = _provider_api_key("anthropic", account_id)
openai_api_key = _provider_api_key("openai", account_id)
pdf_api_key = _text_setting("PDF_API_KEY")
if pdf_api_key:
    os.environ.setdefault("PDF_API_KEY", pdf_api_key)

if not anthropic_api_key and not openai_api_key:
    st.warning(
        "No LLM API key is configured yet. Save an Anthropic or OpenAI key in Account API keys below, "
        "or add a deployment key in hosting secrets."
    )

st.markdown(
    """
    <div class="shell">
        <div class="panel-label">Upload</div>
        <div class="shell-title">Choose an identity document</div>
        <div class="shell-copy">
            Pick the extraction provider for this session, then drop a file into the larger upload target below.
        </div>
    </div>
    """,
    unsafe_allow_html=True,
)

_render_account_key_settings(account_id, account_label, is_logged_in)

provider_options = list(PROVIDER_LABELS)
selected_provider = st.radio(
    "Extraction provider",
    options=provider_options,
    format_func=lambda value: PROVIDER_LABELS[value],
    horizontal=True,
    index=provider_options.index(_selected_provider()),
    key="llm_provider",
)
selected_provider = normalize_provider(selected_provider)
selected_provider_label = PROVIDER_LABELS[selected_provider]
selected_provider_key = _provider_key_name(selected_provider)
selected_provider_api_key = _provider_api_key(selected_provider, account_id)
selected_provider_key_source, selected_provider_key_hint = _provider_key_source(selected_provider, account_id)
_, selected_model = resolve_llm_settings(selected_provider)

st.caption(
    f"Session provider: {selected_provider_label} | Model: `{selected_model}`"
)

if selected_provider_key_source == "account":
    st.caption(f"Using saved account key `{selected_provider_key_hint}`.")
elif selected_provider_key_source == "deployment":
    st.caption(f"Using deployment key `{selected_provider_key_hint}`.")

if not selected_provider_api_key:
    st.warning(
        f"{selected_provider_label} is selected, but `{selected_provider_key}` is not configured yet. "
        "Save it in Account API keys above, or use a deployment secret."
    )

uploaded_file = st.file_uploader(
    label="Upload ID document",
    type=["png", "jpg", "jpeg", "pdf"],
    help="Supported formats: PNG, JPG, JPEG, PDF",
)

if uploaded_file is None:
    _render_empty_state()
    st.stop()

max_upload_mb = _int_setting("MAX_UPLOAD_MB", 15)
uploaded_bytes = uploaded_file.getvalue()
if len(uploaded_bytes) > max_upload_mb * 1024 * 1024:
    st.error(f"The uploaded file exceeds the configured limit of {max_upload_mb} MB.")
    st.stop()

tmp_path = _ensure_temp_file(uploaded_file)
suffix = Path(uploaded_file.name).suffix.lower()

meta1, meta2, meta3 = st.columns(3, gap="medium")
meta1.metric("File name", uploaded_file.name)
meta2.metric("Format", suffix.replace(".", "").upper())
meta3.metric("Size", _format_size(len(uploaded_bytes)))

left_col, right_col = st.columns([1.05, 0.95], gap="large")

with left_col:
    st.markdown(
        """
        <div class="shell">
            <div class="panel-label">Preview</div>
            <div class="shell-title">Document viewer</div>
            <div class="shell-copy">
                Review the uploaded file before you send it through the extractor.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if suffix == ".pdf":
        _render_pdf_preview(uploaded_bytes, uploaded_file.name)
    else:
        st.image(
            uploaded_bytes,
            caption=uploaded_file.name,
            width='stretch',
        )

with right_col:
    st.markdown(
        """
        <div class="shell">
            <div class="panel-label">Extraction</div>
            <div class="shell-title">Result workspace</div>
            <div class="shell-copy">
                Results stay in the page, and the temporary uploaded file is deleted after the extraction attempt finishes.
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    extract_clicked = st.button(
        "Extract Fields",
        type="primary",
        disabled=not selected_provider_api_key,
        width='stretch',
    )

    if extract_clicked:
        st.session_state.extraction_result = None

        if not selected_provider_api_key:
            st.session_state.extraction_result = {
                "status": "error",
                "title": f"{selected_provider_label} is not ready",
                "provider_label": selected_provider_label,
                "model": selected_model,
                "message": (
                    f"{selected_provider_label} extraction requires `{selected_provider_key}` to be configured."
                ),
                "request_id": "",
                "show_switch_hint": False,
                "raw": "",
            }
        else:
            try:
                crew_builder = ProductionDocumentFieldExtractorCrew()
                crew_builder.provider_override = selected_provider
                crew_builder.api_key_override = selected_provider_api_key
                with st.spinner("Analyzing document. This usually takes 30 to 90 seconds."):
                    crew_instance = crew_builder.crew()
                    actual_provider = getattr(crew_instance, "_resolved_provider", selected_provider)
                    actual_model = getattr(crew_instance, "_resolved_model", selected_model)
                    result = crew_instance.kickoff(
                        inputs={"document_path": tmp_path}
                    )
                    st.session_state.extraction_result = {
                        "status": "ok",
                        "raw": result.raw,
                        "provider_label": PROVIDER_LABELS.get(actual_provider, selected_provider_label),
                        "model": actual_model,
                    }
            except Exception as exc:
                error_payload = _format_extraction_error(
                    exc,
                    selected_provider,
                    openai_available=bool(openai_api_key),
                )
                st.session_state.extraction_result = {
                    "status": "error",
                    "provider_label": selected_provider_label,
                    "model": selected_model,
                    **error_payload,
                }
            finally:
                _clear_temp_file()

    result_state = st.session_state.get("extraction_result")

    if result_state is None:
        st.markdown(
            """
            <div class="placeholder-card">
                Click <strong>Extract Fields</strong> to run the CrewAI pipeline on the uploaded document.
            </div>
            """,
            unsafe_allow_html=True,
        )
    elif result_state["status"] == "error":
        _render_extraction_error(result_state)
    else:
        raw = result_state["raw"]
        data = _parse_crew_output(raw)

        if data:
            validation_result = _validate_extraction_output(data, raw)
            if not validation_result["ok"]:
                rejected_state = {
                    "status": "error",
                    "title": validation_result["title"],
                    "message": validation_result["message"],
                    "provider_label": result_state.get("provider_label", selected_provider_label),
                    "model": result_state.get("model", selected_model),
                    "request_id": "",
                    "show_switch_hint": False,
                    "raw": validation_result["raw"],
                }
                _render_extraction_error(rejected_state)
                st.stop()

            filled_fields = sum(1 for key in FIELD_LABELS if data.get(key))
            st.markdown(
                f"""
                <div class="summary-banner">
                    {filled_fields} of {len(FIELD_LABELS)} fields were populated successfully.
                </div>
                """,
                unsafe_allow_html=True,
            )

            summary_tab, json_tab = st.tabs(["Field Summary", "JSON Output"])
            with summary_tab:
                _render_field_cards(data)
            with json_tab:
                with st.expander("Open JSON", expanded=True):
                    st.json(data)
        else:
            st.warning("The agent response could not be parsed as JSON. Showing raw output instead.")
            st.code(raw, language="text")
