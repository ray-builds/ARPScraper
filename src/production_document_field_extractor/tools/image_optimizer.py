from crewai.tools import BaseTool
from pydantic import BaseModel, Field
from typing import Type
import requests
import base64
import io
import os
from PIL import Image, ImageOps
import json

MAX_IMAGE_WIDTH = 768
JPEG_QUALITY = 60


def _remote_urls_enabled() -> bool:
    """Allow remote URL processing only when explicitly enabled."""
    return os.getenv("ALLOW_REMOTE_DOCUMENT_URLS", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }

class ImageOptimizerInput(BaseModel):
    """Input schema for Image Optimizer Tool."""
    image_url: str = Field(
        ...,
        description=(
            "URL or local file path of the image to download and optimize. "
            "Accepts http/https URLs or absolute local paths. "
            "Supported formats: PNG, JPG, JPEG, TIFF."
        )
    )

class ImageOptimizerTool(BaseTool):
    """Tool for downloading and optimizing images from URLs."""

    name: str = "Image Optimizer"
    description: str = (
        "Downloads images from URLs, optimizes them by resizing to max 768px width "
        "and compressing to JPEG format with 60% quality. Returns base64 encoded "
        "optimized image data with compression statistics. Supports PNG, JPG, JPEG, TIFF formats."
    )
    args_schema: Type[BaseModel] = ImageOptimizerInput

    def _run(self, image_url: str) -> str:
        try:
            is_url = image_url.startswith(('http://', 'https://'))

            if is_url and not _remote_urls_enabled():
                return json.dumps({
                    "error": (
                        "Remote image URLs are disabled for this deployment. "
                        "Upload the file directly instead."
                    ),
                    "success": False
                })

            # ── Acquire raw bytes ─────────────────────────────────────────────
            if is_url:
                response = requests.get(image_url, timeout=30, stream=True)
                response.raise_for_status()

                content_type = response.headers.get('content-type', '').lower()
                if not any(t in content_type for t in ['image/png', 'image/jpeg', 'image/jpg', 'image/tiff']):
                    return json.dumps({
                        "error": f"Unsupported content type: {content_type}. Supported: PNG, JPG, JPEG, TIFF",
                        "success": False
                    })

                image_bytes = response.content
                original_size = len(image_bytes)
            else:
                # Local file path
                if not os.path.exists(image_url):
                    return json.dumps({
                        "error": f"Local file not found: {image_url}",
                        "success": False
                    })
                ext = image_url.split('.')[-1].lower()
                if ext not in ('png', 'jpg', 'jpeg', 'tiff', 'bmp'):
                    return json.dumps({
                        "error": f"Unsupported file extension: .{ext}. Supported: PNG, JPG, JPEG, TIFF",
                        "success": False
                    })
                with open(image_url, 'rb') as f:
                    image_bytes = f.read()
                original_size = len(image_bytes)

            # Open image
            image = Image.open(io.BytesIO(image_bytes))
            
            # Convert to RGB if necessary (for PNG with transparency)
            if image.mode in ('RGBA', 'LA', 'P'):
                # Create white background for transparent images
                rgb_image = Image.new('RGB', image.size, (255, 255, 255))
                if image.mode == 'P':
                    image = image.convert('RGBA')
                rgb_image.paste(image, mask=image.split()[-1] if image.mode == 'RGBA' else None)
                image = rgb_image
            elif image.mode != 'RGB':
                image = image.convert('RGB')

            # Get original dimensions
            original_width, original_height = image.size

            # Resize aggressively to keep the downstream LLM payload compact.
            max_width = MAX_IMAGE_WIDTH
            if original_width > max_width:
                # Calculate new height maintaining aspect ratio
                aspect_ratio = original_height / original_width
                new_width = max_width
                new_height = int(max_width * aspect_ratio)
                
                # Resize image using high-quality resampling
                image = image.resize((new_width, new_height), Image.Resampling.LANCZOS)
            
            # Auto-orient image (fix rotation based on EXIF data)
            image = ImageOps.exif_transpose(image)

            # Compress to a smaller JPEG to reduce token-heavy base64 payloads.
            output_buffer = io.BytesIO()
            image.save(output_buffer, format='JPEG', quality=JPEG_QUALITY, optimize=True)
            
            # Get compressed image data
            compressed_data = output_buffer.getvalue()
            compressed_size = len(compressed_data)
            
            # Calculate compression ratio
            compression_ratio = (1 - compressed_size / original_size) * 100 if original_size > 0 else 0
            
            # Convert to base64
            base64_data = base64.b64encode(compressed_data).decode('utf-8')
            
            # Check if final size is reasonable (max 10MB base64)
            if len(base64_data) > 10 * 1024 * 1024:
                return json.dumps({
                    "error": "Optimized image is still too large for processing (>10MB base64). Try a smaller source image.",
                    "success": False
                })

            return json.dumps({
                "success": True,
                "base64_data": base64_data,
                "statistics": {
                    "original_size_bytes": original_size,
                    "compressed_size_bytes": compressed_size,
                    "compression_ratio_percent": round(compression_ratio, 2),
                    "original_dimensions": f"{original_width}x{original_height}",
                    "final_dimensions": f"{image.width}x{image.height}",
                    "format": "JPEG",
                    "quality": f"{JPEG_QUALITY}%"
                }
            })

        except requests.exceptions.RequestException as e:
            return json.dumps({
                "error": f"Failed to download image from URL: {str(e)}",
                "success": False
            })
        except Exception as e:
            return json.dumps({
                "error": f"Image processing failed: {str(e)}. Returning error instead of original.",
                "success": False
            })
