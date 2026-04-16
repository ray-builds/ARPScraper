"""
ARP Global Capital — ID Document Field Extractor
Streamlit UI wrapping the CrewAI backend.

Run with:
    streamlit run app.py
"""

import atexit
import json
import os
import re
import sys
import tempfile
from pathlib import Path

import streamlit as st

# ── Make the CrewAI package importable from the project root ──────────────────
_SRC = str(Path(__file__).parent / "src")
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from production_document_field_extractor.crew import ProductionDocumentFieldExtractorCrew

# ── Page configuration ────────────────────────────────────────────────────────
st.set_page_config(
    page_title="ARP Document Extractor",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ── Minimal custom CSS (no fragile UI tricks — just readability) ──────────────
st.markdown(
    """
    <style>
    /* Make the JSON expander stand out */
    [data-testid="stExpander"] {
        border: 1px solid #e0e0e0;
        border-radius: 8px;
    }
    /* Slightly larger metric values */
    [data-testid="stMetricValue"] {
        font-size: 1rem !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# ── Header ────────────────────────────────────────────────────────────────────
st.title("ARP Global Capital — ID Document Extractor")
st.caption(
    "Upload a passport, driver's license, or national ID. "
    "The AI agent will extract all key fields and return structured JSON."
)
st.divider()

# ── Environment guard ─────────────────────────────────────────────────────────
if not os.environ.get("ANTHROPIC_API_KEY"):
    st.error(
        "ANTHROPIC_API_KEY is not set. "
        "Add it to your .env file or set it in your terminal before launching the app."
    )
    st.stop()

# ── File uploader ─────────────────────────────────────────────────────────────
uploaded_file = st.file_uploader(
    label="Upload ID Document",
    type=["png", "jpg", "jpeg", "pdf"],
    help="Supported formats: PNG, JPG, JPEG, PDF",
)

# ── Session-state helpers ─────────────────────────────────────────────────────
# We persist the temp-file path between Streamlit reruns so the file stays on
# disk while the user interacts with the page (clicks Extract, reads results).

def _cleanup_temp(path: str) -> None:
    """Remove a temp file silently — called on session end via atexit."""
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


def _parse_crew_output(raw: str) -> dict | None:
    """
    Extract a JSON object from the crew's raw string output.
    Handles: plain JSON, markdown code fences (```json ... ```).
    Returns a dict on success, None on failure.
    """
    text = raw.strip()

    # Strip markdown code fences if present
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1).strip()

    # Grab the first {...} block in case there is surrounding prose
    brace = re.search(r"\{[\s\S]*\}", text)
    if brace:
        text = brace.group(0)

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None


# ── Main UI ───────────────────────────────────────────────────────────────────
if uploaded_file is not None:

    # Fingerprint the upload so we only write a new temp file when the user
    # picks a different document (Streamlit reruns on every widget interaction).
    fingerprint = f"{uploaded_file.name}_{uploaded_file.size}"

    if st.session_state.get("file_fingerprint") != fingerprint:
        # Clean up the previous temp file
        _cleanup_temp(st.session_state.get("tmp_path", ""))

        st.session_state.tmp_path = _save_upload_to_temp(uploaded_file)
        st.session_state.file_fingerprint = fingerprint
        st.session_state.extraction_result = None   # reset result for new file

    tmp_path: str = st.session_state.tmp_path
    suffix = Path(uploaded_file.name).suffix.lower()

    # ── Two-column layout ─────────────────────────────────────────────────────
    col1, col2 = st.columns(2, gap="large")

    # ── LEFT: Document Preview ────────────────────────────────────────────────
    with col1:
        st.subheader("Document Preview")

        if suffix == ".pdf":
            try:
                import fitz  # pymupdf

                doc = fitz.open(tmp_path)
                page_count = len(doc)
                pix = doc[0].get_pixmap(dpi=150)
                img_bytes = pix.tobytes("png")
                doc.close()

                st.image(
                    img_bytes,
                    caption=f"{uploaded_file.name} — Page 1 of {page_count}",
                    use_container_width=True,
                )
                if page_count > 1:
                    st.info(
                        f"This PDF has {page_count} pages. "
                        "The agent processes page 1 only."
                    )
            except ImportError:
                st.warning(
                    "PyMuPDF is not installed — PDF preview unavailable. "
                    "Install it with: `pip install pymupdf`"
                )
                st.write(f"**File ready for extraction:** `{uploaded_file.name}`")
            except Exception as exc:
                st.error(f"PDF preview error: {exc}")
        else:
            st.image(
                uploaded_file.getvalue(),
                caption=uploaded_file.name,
                use_container_width=True,
            )

    # ── RIGHT: Extraction Controls + Results ──────────────────────────────────
    with col2:
        st.subheader("Extracted Fields")

        extract_clicked = st.button(
            "Run Extraction",
            type="primary",
            use_container_width=True,
        )

        if extract_clicked:
            st.session_state.extraction_result = None  # clear stale result

            with st.spinner(
                "Agent is analyzing the document… "
                "This typically takes 30–90 seconds."
            ):
                try:
                    result = ProductionDocumentFieldExtractorCrew().crew().kickoff(
                        inputs={"document_path": tmp_path}
                    )
                    st.session_state.extraction_result = {
                        "status": "ok",
                        "raw": result.raw,
                    }
                except Exception as exc:
                    st.session_state.extraction_result = {
                        "status": "error",
                        "message": str(exc),
                    }

        # ── Display result ────────────────────────────────────────────────────
        result_state = st.session_state.get("extraction_result")

        if result_state is None:
            st.info("Click **Run Extraction** to start the agent.")

        elif result_state["status"] == "error":
            st.error(f"Extraction failed:\n\n{result_state['message']}")

        else:
            raw = result_state["raw"]
            data = _parse_crew_output(raw)

            if data:
                # ── Expander acts as the "pop-up widget" ─────────────────────
                with st.expander("Full JSON Output", expanded=True):
                    st.json(data)

                st.divider()

                # ── Field-by-field summary (readable at a glance) ─────────────
                st.markdown("**Field Summary**")

                FIELD_LABELS = {
                    "document_type":    "Document Type",
                    "full_name":        "Full Name",
                    "date_of_birth":    "Date of Birth",
                    "document_number":  "Document Number",
                    "expiry_date":      "Expiry Date",
                    "place_of_birth":   "Place of Birth",
                    "place_of_issuance":"Place of Issuance",
                    "address":          "Address",
                }

                # Render in a 2-column mini-grid so the list doesn't stretch forever
                field_items = list(FIELD_LABELS.items())
                for i in range(0, len(field_items), 2):
                    m1, m2 = st.columns(2)
                    key1, label1 = field_items[i]
                    m1.metric(label=label1, value=str(data.get(key1) or "—"))
                    if i + 1 < len(field_items):
                        key2, label2 = field_items[i + 1]
                        m2.metric(label=label2, value=str(data.get(key2) or "—"))

            else:
                # JSON parsing failed — show raw text so nothing is hidden
                st.warning(
                    "The agent's response could not be parsed as JSON. "
                    "Showing raw output:"
                )
                st.code(raw, language="text")
