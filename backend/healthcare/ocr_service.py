"""PDF text extraction (PyMuPDF) and OCR extraction (Tesseract) service."""

from __future__ import annotations

import io
import logging
import shutil
from dataclasses import dataclass
from pathlib import Path

from backend.config import get_settings

logger = logging.getLogger("memoryguard.healthcare.ocr")


@dataclass
class ExtractionResult:
    """Result of document text extraction and OCR pipeline."""

    text: str
    method: str
    ocr_used: bool
    warnings: list[str]


class OCRService:
    """Extracts text from PDF, JPG, and PNG healthcare documents."""

    def __init__(self, tesseract_cmd: str | None = None) -> None:
        self.tesseract_cmd = tesseract_cmd or get_settings().tesseract_cmd

    def _resolve_tesseract_binary(self) -> str | None:
        if self.tesseract_cmd and Path(self.tesseract_cmd).exists():
            return self.tesseract_cmd
        which_path = shutil.which("tesseract")
        if which_path:
            return which_path
        win_default = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
        if win_default.exists():
            return str(win_default)
        return None

    def _run_tesseract_on_image(self, image_obj) -> str:
        import pytesseract

        binary = self._resolve_tesseract_binary()
        if not binary:
            raise RuntimeError(
                "Tesseract OCR binary is not installed or TESSERACT_CMD is not configured."
            )
        pytesseract.pytesseract.tesseract_cmd = binary
        return pytesseract.image_to_string(image_obj) or ""

    def extract_text_from_bytes(self, raw_bytes: bytes, mime_type: str, filename: str = "document") -> ExtractionResult:
        """Extract text directly from in-memory PDF/image bytes without unencrypted temp files."""
        warnings: list[str] = []

        if mime_type in {"image/jpeg", "image/png"}:
            from PIL import Image

            with Image.open(io.BytesIO(raw_bytes)) as img:
                try:
                    text = self._run_tesseract_on_image(img).strip()
                    return ExtractionResult(
                        text=text,
                        method="tesseract_ocr",
                        ocr_used=True,
                        warnings=warnings,
                    )
                except Exception as exc:
                    warnings.append(str(exc))
                    logger.warning("Image OCR failed for %s: %s", filename, exc)
                    return ExtractionResult(
                        text="",
                        method="ocr_unavailable",
                        ocr_used=True,
                        warnings=warnings,
                    )

        if mime_type == "application/pdf":
            import fitz

            extracted_chunks: list[str] = []
            ocr_used = False
            doc = fitz.open(stream=raw_bytes, filetype="pdf")
            try:
                for page in doc:
                    page_text = (page.get_text("text") or "").strip()
                    if page_text:
                        extracted_chunks.append(page_text)
                    else:
                        ocr_used = True
                        try:
                            from PIL import Image

                            pix = page.get_pixmap(dpi=200)
                            img = Image.open(io.BytesIO(pix.tobytes("png")))
                            ocr_text = self._run_tesseract_on_image(img).strip()
                            if ocr_text:
                                extracted_chunks.append(ocr_text)
                        except Exception as exc:
                            warnings.append(str(exc))
            finally:
                doc.close()

            method = "pymupdf+tesseract_ocr" if ocr_used else "pymupdf_text"
            return ExtractionResult(
                text="\n\n".join(extracted_chunks).strip(),
                method=method,
                ocr_used=ocr_used,
                warnings=warnings,
            )

        raise ValueError(f"Unsupported MIME type for extraction: {mime_type}")

    def extract_text(self, file_path: Path, mime_type: str) -> ExtractionResult:
        """Extract text from disk file (decrypting in-memory first if encrypted at rest)."""
        raw_bytes = file_path.read_bytes()
        if raw_bytes.startswith(b"MGENC1:"):
            from backend.privacy.encryption import EncryptionManager

            raw_bytes = EncryptionManager().decrypt_bytes(raw_bytes)
        return self.extract_text_from_bytes(raw_bytes, mime_type, filename=file_path.name)
