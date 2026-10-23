"""
DOCX Validation Service.

Validates that any generated .docx file is physically and structurally intact
before it is served or packaged into a ZIP archive:
1. Verifies the file exists and is non-empty.
2. Opens the container as a ZIP archive and verifies CRC checksums.
3. Parses every XML part (document.xml, [Content_Types].xml, relationships, styles, headers, footers)
   using standard XML parser to guarantee well-formed XML.
4. Loads the document with python-docx Document() to verify OOXML model consistency.
5. If LibreOffice (soffice) is available on the host system, runs headless conversion to verify rendering.
"""

import logging
import os
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Optional, Tuple
import docx

logger = logging.getLogger(__name__)


def validate_docx_file(file_path: Path | str) -> Tuple[bool, Optional[str]]:
    """Validates a generated .docx file. Returns (True, None) if valid, or (False, error_reason)."""
    p = Path(file_path)

    # 1. File existence and size check
    if not p.exists():
        return False, f"File does not exist: {p}"
    try:
        size = p.stat().st_size
        if size < 1000:
            return False, f"File size is unusually small ({size} bytes), likely corrupted."
    except Exception as e:
        return False, f"Error inspecting file {p}: {e}"

    # 2. ZIP container check
    if not zipfile.is_zipfile(p):
        return False, f"File is not a valid ZIP container: {p.name}"

    try:
        with zipfile.ZipFile(p, "r") as zf:
            bad_file = zf.testzip()
            if bad_file:
                return False, f"Corrupted file inside docx archive: {bad_file}"

            # 3. Verify well-formed XML in all XML / RELS parts
            for item in zf.namelist():
                if item.endswith(".xml") or item.endswith(".rels"):
                    try:
                        raw_xml = zf.read(item)
                        ET.fromstring(raw_xml)
                    except ET.ParseError as pe:
                        return False, f"Malformed XML in {item}: {pe}"
    except Exception as e:
        return False, f"Failed opening zip archive: {e}"

    # 4. python-docx library parse check
    try:
        doc = docx.Document(str(p))
        # Ensure paragraphs and tables can be traversed without error
        _ = len(doc.paragraphs)
        _ = len(doc.tables)
    except Exception as e:
        return False, f"python-docx failed to open and parse document: {e}"

    # 5. LibreOffice headless conversion check (if soffice is installed)
    soffice_path = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice_path:
        with tempfile.TemporaryDirectory() as tmp_dir:
            try:
                cmd = [
                    soffice_path,
                    "--headless",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    tmp_dir,
                    str(p.resolve()),
                ]
                proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15)
                if proc.returncode != 0:
                    err_msg = proc.stderr.decode("utf-8", errors="replace").strip()
                    return False, f"LibreOffice headless failed to convert {p.name}: {err_msg}"
            except subprocess.TimeoutExpired:
                logger.warning("LibreOffice headless check timed out; continuing since XML/docx passed.")
            except Exception as e:
                logger.warning(f"LibreOffice headless invocation failed: {e}")

    return True, None
