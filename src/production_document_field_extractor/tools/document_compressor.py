from crewai.tools import BaseTool
from pydantic import BaseModel, Field
from typing import Type
import requests
import base64
import json
from io import BytesIO
import os

# Note: This tool requires PIL/Pillow for image processing
try:
    from PIL import Image
except ImportError:
    Image = None

# Optional: PyMuPDF for local PDF-to-image conversion (no external API needed)
try:
    import fitz  # pymupdf
    FITZ_AVAILABLE = True
except ImportError:
    FITZ_AVAILABLE = False

MAX_IMAGE_WIDTH = 768
JPEG_QUALITY = 60
PDF_RENDER_DPI = 110


def _remote_urls_enabled() -> bool:
    """Allow remote URL processing only when explicitly enabled."""
    return os.getenv("ALLOW_REMOTE_DOCUMENT_URLS", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }

class DocumentCompressorInput(BaseModel):
    """Input schema for Document Compressor Tool."""
    document_url: str = Field(
        description=(
            "URL or local file path of the document to compress "
            "(PDF, PNG, JPG, JPEG, TIFF). Accepts http/https URLs or absolute local paths."
        )
    )

class DocumentCompressorTool(BaseTool):
    """Tool for compressing documents by downloading from URLs, converting PDFs to images, and compressing to JPEG format."""

    name: str = "document_compressor"
    description: str = (
        "Compresses documents by downloading from URLs, converting PDFs to images via API, "
        "and compressing images to JPEG format with base64 output. Supports PDF, PNG, JPG, JPEG, TIFF formats."
    )
    args_schema: Type[BaseModel] = DocumentCompressorInput

    def _run(self, document_url: str) -> str:
        """
        Downloads (or reads locally) and compresses a document.

        Accepts either an http/https URL or an absolute local file path.

        Returns:
            JSON string with compressed base64 data and statistics
        """
        if not Image:
            return json.dumps({
                "error": "PIL/Pillow library is required for image processing",
                "success": False
            })

        try:
            is_url = document_url.startswith(('http://', 'https://'))

            if is_url and not _remote_urls_enabled():
                return json.dumps({
                    "error": (
                        "Remote document URLs are disabled for this deployment. "
                        "Upload the file directly instead."
                    ),
                    "success": False
                })

            # ── Acquire raw bytes ─────────────────────────────────────────────
            if is_url:
                response = requests.get(document_url, timeout=30)
                response.raise_for_status()
                file_content = response.content
                content_type = response.headers.get('content-type', '').lower()
                # Strip query strings before reading extension
                file_extension = document_url.split('?')[0].split('.')[-1].lower()
            else:
                # Local file path
                if not os.path.exists(document_url):
                    return json.dumps({
                        "error": f"Local file not found: {document_url}",
                        "success": False
                    })
                with open(document_url, 'rb') as f:
                    file_content = f.read()
                content_type = ''
                file_extension = document_url.split('.')[-1].lower()

            original_size = len(file_content)

            result = {
                "original_size_bytes": original_size,
                "source_kind": "remote_url" if is_url else "local_path",
                "success": False
            }

            # ── Route by file type ────────────────────────────────────────────
            if file_extension == 'pdf' or 'pdf' in content_type:
                if not is_url and FITZ_AVAILABLE:
                    # Fast local conversion — no external API needed
                    image_data = self._convert_pdf_locally(document_url)
                else:
                    image_data = self._convert_pdf_to_image(file_content)

                if image_data:
                    compressed_data = self._compress_image(image_data)
                    if compressed_data:
                        result.update(compressed_data)
                        result["conversion_type"] = "pdf_to_image"
                        result["success"] = True
                    else:
                        result["error"] = "Failed to compress converted PDF image"
                else:
                    result["error"] = (
                        "Failed to convert PDF to image. "
                        "For local PDFs, install pymupdf: pip install pymupdf"
                    )

            elif file_extension in ['png', 'jpg', 'jpeg', 'tiff', 'bmp']:
                compressed_data = self._compress_image(file_content)
                if compressed_data:
                    result.update(compressed_data)
                    result["conversion_type"] = "image_compression"
                    result["success"] = True
                else:
                    result["error"] = "Failed to compress image"

            else:
                result["error"] = f"Unsupported file format: {file_extension}"

            return json.dumps(result, indent=2)

        except requests.exceptions.RequestException as e:
            return json.dumps({
                "error": f"Failed to download document: {str(e)}",
                "success": False
            })
        except Exception as e:
            return json.dumps({
                "error": f"Unexpected error: {str(e)}",
                "success": False
            })

    def _convert_pdf_locally(self, pdf_path: str) -> bytes:
        """
        Convert the first page of a local PDF to PNG bytes using PyMuPDF (fitz).
        No external API required.

        Args:
            pdf_path: Absolute path to a local PDF file

        Returns:
            PNG image bytes, or None if conversion fails
        """
        try:
            doc = fitz.open(pdf_path)
            page = doc[0]
            # Keep PDF previews legible while shrinking token-heavy image payloads.
            pix = page.get_pixmap(dpi=PDF_RENDER_DPI)
            img_bytes = pix.tobytes("jpeg", jpg_quality=JPEG_QUALITY)
            doc.close()
            return img_bytes
        except Exception:
            return None

    def _convert_pdf_to_image(self, pdf_content: bytes) -> bytes:
        """
        Convert PDF to image using a free PDF conversion API.
        
        Args:
            pdf_content: PDF file content as bytes
            
        Returns:
            Image content as bytes or None if conversion fails
        """
        try:
            # Try using PDF.co API (free tier available)
            api_key = os.getenv('PDF_API_KEY', '')
            
            # Upload PDF to pdf.co
            upload_url = "https://api.pdf.co/v1/file/upload"
            files = {'file': ('document.pdf', pdf_content, 'application/pdf')}
            headers = {'x-api-key': api_key} if api_key else {}
            
            upload_response = requests.post(upload_url, files=files, headers=headers, timeout=30)
            
            if upload_response.status_code == 200:
                upload_data = upload_response.json()
                if upload_data.get('error') == False:
                    pdf_url = upload_data.get('url')
                    
                    # Convert PDF to image
                    convert_url = "https://api.pdf.co/v1/pdf/convert/to/png"
                    convert_data = {
                        'url': pdf_url,
                        'pages': '0'  # Convert first page only
                    }
                    
                    convert_response = requests.post(convert_url, json=convert_data, headers=headers, timeout=30)
                    
                    if convert_response.status_code == 200:
                        convert_result = convert_response.json()
                        if convert_result.get('error') == False:
                            image_url = convert_result.get('url')
                            if image_url:
                                # Download the converted image
                                image_response = requests.get(image_url, timeout=30)
                                if image_response.status_code == 200:
                                    return image_response.content
            
            # Fallback: Try alternative free API or return None
            return None
            
        except Exception:
            return None

    def _compress_image(self, image_content: bytes) -> dict:
        """
        Compress image to JPEG with lower-token settings for hosted LLM calls.
        
        Args:
            image_content: Image content as bytes
            
        Returns:
            Dictionary with compressed image data and statistics
        """
        try:
            # Open image with PIL
            image = Image.open(BytesIO(image_content))
            
            # Get original dimensions
            original_width, original_height = image.size
            
            # Convert to RGB if necessary (for JPEG compatibility)
            if image.mode in ('RGBA', 'LA', 'P'):
                rgb_image = Image.new('RGB', image.size, (255, 255, 255))
                if image.mode == 'P':
                    image = image.convert('RGBA')
                rgb_image.paste(image, mask=image.split()[-1] if image.mode == 'RGBA' else None)
                image = rgb_image
            elif image.mode != 'RGB':
                image = image.convert('RGB')
            
            # Resize aggressively so the base64 image stays within practical TPM budgets.
            if original_width > MAX_IMAGE_WIDTH:
                ratio = MAX_IMAGE_WIDTH / original_width
                new_height = int(original_height * ratio)
                image = image.resize((MAX_IMAGE_WIDTH, new_height), Image.Resampling.LANCZOS)
            
            # Compress to a smaller JPEG to reduce prompt payload size.
            output_buffer = BytesIO()
            image.save(output_buffer, format='JPEG', quality=JPEG_QUALITY, optimize=True)
            compressed_content = output_buffer.getvalue()
            
            # Encode to base64
            base64_data = base64.b64encode(compressed_content).decode('utf-8')
            
            return {
                "compressed_base64": base64_data,
                "compressed_size_bytes": len(compressed_content),
                "compression_ratio": round(len(compressed_content) / len(image_content), 3),
                "original_dimensions": f"{original_width}x{original_height}",
                "final_dimensions": f"{image.size[0]}x{image.size[1]}",
                "format": "JPEG",
                "quality": JPEG_QUALITY
            }
            
        except Exception as e:
            return {"error": f"Image compression failed: {str(e)}"}
