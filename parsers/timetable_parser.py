"""Parse class timetable documents to extract subjects and their codes per semester.

Extraction strategy (in priority order):
1. Standard pattern: "Subject Name (CODE)" — works for clean text PDFs/DOCX.
2. OCR table pattern: Finds the "Code | Course Name | Faculty" table in OCR
   output and parses each row, handling common OCR errors.
3. Broad code scan: Finds all course-code-like tokens in the text and tries
   to recover the subject name from the surrounding context.

Filtering rules:
- INCLUDE theory subjects (codes like 1BCY302, 22CY51, 1BMAT301A, etc.)
- EXCLUDE laboratory subjects (codes containing YL, PL — e.g. 1BCYL306)
- EXCLUDE project/community codes (codes containing CP, BP — e.g. 1BCP308)
- EXCLUDE codes that are clearly lab practical entries
"""

import re
import logging
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


def _tesseract_available() -> bool:
    """Check whether Tesseract OCR is installed and reachable."""
    try:
        import pytesseract
        pytesseract.get_tesseract_version()
        return True
    except Exception:
        return False


@dataclass
class Subject:
    """A course with its name and code."""
    name: str
    code: str


# ---------------------------------------------------------------------------
# Course-code regex: matches VTU-style codes from multiple scheme years.
#
# Examples that SHOULD match:
#   1BMAT301A, 1BCY302, 1BCY305, 22CY51, 22CY551, 22RM56, 22HS71A
#
# The pattern tolerates OCR noise:
#   - Leading "I" instead of "1"  (IBCY302 -> 1BCY302)
#   - Trailing underscore/pipe    (1BCMAT31A_ -> 1BCMAT31A)
#   - "O" instead of "0"          (1BCYO3O2 -> 1BCY0302... handled by cleaning)
# ---------------------------------------------------------------------------
_CODE_PAT = re.compile(
    r"\b([I1O0]\d?[A-Z]{2,}[A-Z\d]*\d+[A-Z]?)"   # 1-or-I start, letters, digits
    r"|"
    r"\b(\d{2}[A-Z]{2,}\d+[A-Z]?)\b"               # 22CY51 style (2-digit year prefix)
)

# Lab / project code markers — subjects whose code contains these are excluded
_LAB_CODE_MARKERS = re.compile(r"[A-Z](?:YL|PL|CYL|CSL|ECL|EEL)\d", re.IGNORECASE)
_PROJECT_CODE_MARKERS = re.compile(r"[A-Z](?:CP|BP|SP)\d", re.IGNORECASE)


def _clean_code(raw: str) -> str:
    """Normalise an OCR-read course code."""
    code = raw.strip().rstrip("_|.,;: ")
    # Fix common OCR misreads at position 0:
    # "I" → "1" when followed by a digit OR a letter that forms a VTU prefix
    # e.g. IBCY302 → 1BCY302, IBCMAT31A → 1BCMAT31A
    if code and code[0] == "I" and len(code) > 2 and not code.startswith("II"):
        # VTU codes start with digit(s) then letters — "I" is almost always "1"
        code = "1" + code[1:]
    if code and code[0] == "O" and len(code) > 2:
        code = "0" + code[1:]
    # Fix O→0 inside code where digits are expected (after letter block)
    # e.g. 1BCY3O2 -> 1BCY302
    code = re.sub(r"(?<=[A-Z])O(?=\d)", "0", code)
    code = re.sub(r"(?<=\d)O(?=\d)", "0", code)
    return code


def _is_lab_or_project(code: str) -> bool:
    """Return True if the code belongs to a lab, practical, or project subject."""
    if _LAB_CODE_MARKERS.search(code):
        return True
    if _PROJECT_CODE_MARKERS.search(code):
        return True
    # Codes ending in L + digits are often labs (e.g. 1BCYL306)
    if re.search(r"L\d+[A-Z]?$", code):
        return True
    return False


def _clean_subject_name(raw: str) -> str:
    """Clean up an OCR-extracted subject name."""
    name = raw.strip()
    # Remove trailing abbreviation in parens: "(PS)", "(OPJ)", "(DSA)", "(DDCA)"
    name = re.sub(r"\s*\([A-Z]{1,6}\)\s*$", "", name)
    # Remove leading/trailing OCR noise characters
    name = re.sub(r"^[^A-Za-z]+", "", name)
    name = re.sub(r"[^A-Za-z)]+$", "", name)
    # Remove trailing faculty names: "Dr.", "Prof.", "Mr.", "Ms.", etc.
    name = re.sub(r"\s+(?:Dr|Prof|Mr|Ms|Mrs|Smt)\.?\s*.*$", "", name)
    # Collapse multiple spaces
    name = re.sub(r"\s{2,}", " ", name).strip()
    return name


class TimetableParser:
    """Extract subjects (name + code) from class timetable text."""

    # --- Pattern 1: "Subject Name (CODE)" ---------------------------------
    _SUBJECT_PAT = re.compile(
        r"([A-Za-z][A-Za-z &,\-]+?)\s*\((\d{1,2}[A-Za-z*]+\d+[A-Za-z*]*)\)"
    )

    # --- Semester detection ------------------------------------------------
    _SEM_ORDINAL = re.compile(r"(\d+)(?:st|nd|rd|th)\s*sem", re.IGNORECASE)
    _SEM_ROMAN = re.compile(
        r"\b(VIII|VII|VI|IV|V|III|II|I)\s+sem", re.IGNORECASE
    )
    _ROMAN_MAP = {
        "I": 1, "II": 2, "III": 3, "IV": 4, "V": 5,
        "VI": 6, "VII": 7, "VIII": 8,
    }

    # -----------------------------------------------------------------------
    # Public API
    # -----------------------------------------------------------------------

    def extract_subjects(self, text: str) -> List[Subject]:
        """Extract all theory subjects from timetable text.

        Tries multiple strategies and merges results, deduplicating by code.
        """
        if not text.strip():
            return []

        logger.debug("extract_subjects called with %d chars of text", len(text))

        # Collapse newlines that break a subject name across lines
        collapsed = self._collapse_wrapped_lines(text)

        subjects: List[Subject] = []
        seen_codes: set = set()

        # Strategy 1: Standard "Subject Name (CODE)" pattern
        for m in self._SUBJECT_PAT.finditer(collapsed):
            name = m.group(1).strip()
            code = _clean_code(m.group(2))
            if _is_lab_or_project(code):
                logger.debug("  [pat1] SKIP lab/project: %s (%s)", name, code)
                continue
            if code not in seen_codes:
                seen_codes.add(code)
                subjects.append(Subject(name=name, code=code))
                logger.debug("  [pat1] FOUND: %s (%s)", name, code)

        # Strategy 2: OCR table — "Code | Course Name | Faculty" rows
        ocr_subjects = self._extract_from_ocr_table(text, set(seen_codes))
        for s in ocr_subjects:
            if s.code not in seen_codes:
                seen_codes.add(s.code)
                subjects.append(s)

        # Strategy 3: Broad code scan for any remaining codes in text
        broad_subjects = self._extract_broad_scan(text, set(seen_codes))
        for s in broad_subjects:
            if s.code not in seen_codes:
                seen_codes.add(s.code)
                subjects.append(s)

        logger.debug("extract_subjects returning %d subjects", len(subjects))
        return subjects

    # -----------------------------------------------------------------------
    # Strategy 2: OCR table extraction
    # -----------------------------------------------------------------------

    # Matches a course code at or near the start of a chunk of text
    _OCR_ROW_PAT = re.compile(
        r"([I1O0]\d?[A-Z]{2,}[A-Z\d]*\d+[A-Z]?)"   # code
        r"[_|.\s]+"                                    # separator
        r"([A-Z][A-Za-z &,\-/]+(?:\([A-Z]+\))?)"      # course name
    )

    def _extract_from_ocr_table(self, text: str, already_seen: set) -> List[Subject]:
        """Parse the 'Code | Course Name | Faculty' table from OCR text."""
        subjects: List[Subject] = []

        for m in self._OCR_ROW_PAT.finditer(text):
            raw_code = m.group(1).strip()
            raw_name = m.group(2).strip()
            code = _clean_code(raw_code)

            if code in already_seen:
                continue

            if _is_lab_or_project(code):
                logger.debug("  [ocr_table] SKIP lab/project: %s (%s)", raw_name, code)
                continue

            name = _clean_subject_name(raw_name)

            if len(name) < 4:
                logger.debug("  [ocr_table] SKIP short name: %r (%s)", name, code)
                continue

            # Skip header rows
            name_lower = name.lower()
            if any(kw in name_lower for kw in [
                "course name", "faculty", "proctor", "tutorial",
            ]):
                logger.debug("  [ocr_table] SKIP header/non-subject: %r", name)
                continue

            # Skip community project / societal project by name
            if any(kw in name_lower for kw in [
                "community project", "societal project",
            ]):
                logger.debug("  [ocr_table] SKIP project by name: %r (%s)", name, code)
                continue

            already_seen.add(code)
            subjects.append(Subject(name=name, code=code))
            logger.debug("  [ocr_table] FOUND: %s (%s)", name, code)

        return subjects

    # -----------------------------------------------------------------------
    # Strategy 3: Broad scan — find codes we missed and recover names
    # -----------------------------------------------------------------------

    def _extract_broad_scan(self, text: str, already_seen: set) -> List[Subject]:
        """Scan for any course codes not yet captured."""
        subjects: List[Subject] = []

        for m in _CODE_PAT.finditer(text):
            raw_code = (m.group(1) or m.group(2)).strip()
            code = _clean_code(raw_code)

            if code in already_seen:
                continue
            if _is_lab_or_project(code):
                logger.debug("  [broad] SKIP lab/project code: %s", code)
                continue
            if len(code) < 4:
                continue

            # Try to find the subject name near this code
            name = self._recover_name_near_code(text, m.start(), m.end())
            if not name:
                logger.debug("  [broad] SKIP no name for code: %s", code)
                continue

            already_seen.add(code)
            subjects.append(Subject(name=name, code=code))
            logger.debug("  [broad] FOUND: %s (%s)", name, code)

        return subjects

    @staticmethod
    def _recover_name_near_code(text: str, code_start: int, code_end: int) -> str:
        """Try to find the subject name adjacent to a code match."""
        # Look for text after the code (CODE  Subject Name)
        after = text[code_end:code_end + 120]
        # Strip separator characters
        after = re.sub(r"^[_|.\s]+", "", after)
        # Grab words until we hit a code-like token, faculty name, or end
        m = re.match(
            r"([A-Z][A-Za-z &,\-/]+(?:\([A-Z]+\))?)",
            after,
        )
        if m:
            name = _clean_subject_name(m.group(1))
            name_lower = name.lower()
            if len(name) >= 4 and "course name" not in name_lower and "faculty" not in name_lower:
                return name

        # Look for text before the code (Subject Name (CODE))
        before = text[max(0, code_start - 120):code_start]
        m = re.search(
            r"([A-Z][A-Za-z &,\-]+)\s*$",
            before,
        )
        if m:
            name = _clean_subject_name(m.group(1))
            if len(name) >= 4:
                return name

        return ""

    # -----------------------------------------------------------------------
    # Semester detection
    # -----------------------------------------------------------------------

    def detect_semester(self, text: str) -> Optional[int]:
        m = self._SEM_ORDINAL.search(text)
        if m:
            return int(m.group(1))
        m = self._SEM_ROMAN.search(text)
        if m:
            roman = m.group(1).upper()
            return self._ROMAN_MAP.get(roman)
        # OCR format: "SEMESTER: 3" or "SEMESTER:3"
        m = re.search(r"SEMESTER\s*[:\-]\s*(\d+)", text, re.IGNORECASE)
        if m:
            return int(m.group(1))
        return None

    # -----------------------------------------------------------------------
    # Text pre-processing
    # -----------------------------------------------------------------------

    @staticmethod
    def _collapse_wrapped_lines(text: str) -> str:
        """Join a line without '(' to the next line if the next line has '('.

        This handles subject names that wrap across lines, e.g.:
            Operating System and Linux System
            Programming (1BCY303)
        """
        lines = text.split("\n")
        collapsed = []
        i = 0
        while i < len(lines):
            stripped = lines[i].strip()
            if not stripped:
                i += 1
                continue
            is_partial = (
                "(" not in stripped
                and ")" not in stripped
                and re.match(r"^[A-Z][a-z]", stripped)
                and not re.search(r"\bsem(?:ester)?\b", stripped, re.IGNORECASE)
                and not re.search(r"\btimetable\b", stripped, re.IGNORECASE)
                and not re.search(r"\bclass\b", stripped, re.IGNORECASE)
            )
            if is_partial and i + 1 < len(lines) and "(" in lines[i + 1]:
                collapsed.append(stripped + " " + lines[i + 1].strip())
                i += 2
            else:
                collapsed.append(stripped)
                i += 1
        return "\n".join(collapsed)

    # -----------------------------------------------------------------------
    # File-level parsers
    # -----------------------------------------------------------------------

    def parse_pdf(self, pdf_path: str) -> tuple:
        """Return (semester, subjects) from a PDF timetable."""
        from PyPDF2 import PdfReader
        reader = PdfReader(pdf_path)
        text_parts = []
        for page in reader.pages:
            page_text = page.extract_text()
            if page_text:
                text_parts.append(page_text)
        full_text = "\n".join(text_parts)

        semester = self.detect_semester(full_text)
        subjects = self.extract_subjects(full_text)

        # If no subjects found, try OCR on embedded images
        if not subjects:
            logger.debug("No subjects from text extraction, trying OCR...")
            ocr_text = self._ocr_pdf(pdf_path)
            if ocr_text:
                logger.debug("OCR produced %d chars", len(ocr_text))
                if not semester:
                    semester = self.detect_semester(ocr_text)
                subjects = self.extract_subjects(ocr_text)

        return semester, subjects

    # -----------------------------------------------------------------------
    # Multi-semester documents (one PDF that lists several semesters)
    # -----------------------------------------------------------------------

    # A line that starts a semester section, e.g. "3rd Semester Subjects",
    # "V Semester", "VII SEM", "Semester: 5".
    _SEM_HEADING_PAT = re.compile(
        r"^[ \t]*(?:"
        r"(?P<ord>\d{1,2})(?:st|nd|rd|th)[ \t]*sem(?:ester)?\b"
        r"|(?P<rom>VIII|VII|VI|IV|V|III|II|I)[ \t]+sem(?:ester)?\b"
        r"|sem(?:ester)?[ \t]*[:\-]?[ \t]*(?P<num>\d{1,2})\b"
        r")",
        re.IGNORECASE | re.MULTILINE,
    )

    # An explicit "CODE | Subject name" line (the format the app's editor uses).
    # Accepts placeholder codes such as "22**75*" (open elective).
    _PIPE_LINE_PAT = re.compile(
        r"^[ \t]*(?P<code>[A-Za-z0-9*]{4,14})[ \t]*\|[ \t]*(?P<name>[A-Za-z][^|\n]*?)[ \t]*$",
        re.MULTILINE,
    )

    def split_by_semester(self, text: str) -> dict:
        """Split text into {semester: section_text} using semester headings.

        Returns {} unless at least two DIFFERENT semesters have headings, so a
        normal single-semester timetable (which may mention its semester once
        in a header) is left to the regular single-semester path.
        """
        marks = []
        for m in self._SEM_HEADING_PAT.finditer(text):
            if m.group("ord"):
                sem = int(m.group("ord"))
            elif m.group("rom"):
                sem = self._ROMAN_MAP.get(m.group("rom").upper())
            else:
                sem = int(m.group("num"))
            if sem and 1 <= sem <= 8:
                marks.append((m.start(), m.end(), sem))

        if len({sem for _, _, sem in marks}) < 2:
            return {}

        sections: dict = {}
        for i, (_, end, sem) in enumerate(marks):
            stop = marks[i + 1][0] if i + 1 < len(marks) else len(text)
            sections[sem] = sections.get(sem, "") + "\n" + text[end:stop]
        return sections

    def extract_subjects_from_section(self, text: str) -> List[Subject]:
        """extract_subjects() plus explicit "CODE | Name" lines it may miss."""
        subjects = self.extract_subjects(text)
        seen = {s.code for s in subjects}
        for m in self._PIPE_LINE_PAT.finditer(text):
            code, name = m.group("code"), m.group("name").strip()
            if not any(ch.isdigit() or ch == "*" for ch in code):
                continue  # e.g. a header row like "Code | Course Name"
            if code in seen or _is_lab_or_project(code):
                continue
            seen.add(code)
            subjects.append(Subject(name=name, code=code))
        # Keep the order of appearance in the document.
        order = {m.group("code"): m.start() for m in self._PIPE_LINE_PAT.finditer(text)}
        subjects.sort(key=lambda sub: order.get(sub.code, 10**9))
        return subjects

    def parse_text_multi(self, text: str) -> dict:
        """Return {semester: [Subject]} for text that lists several semesters."""
        result = {}
        for sem, section in self.split_by_semester(text).items():
            subjects = self.extract_subjects_from_section(section)
            if subjects:
                result[sem] = subjects
        return result

    def parse_pdf_multi(self, pdf_path: str) -> dict:
        """Return {semester: [Subject]} from a PDF that covers several semesters.

        Returns {} when the PDF is not a multi-semester document (or has no
        extractable text), so callers can fall back to parse_pdf().
        """
        from PyPDF2 import PdfReader
        reader = PdfReader(pdf_path)
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
        if not text.strip():
            return {}
        return self.parse_text_multi(text)

    def parse_image(self, image_path: str) -> tuple:
        """Return (semester, subjects) from an image file (JPG/PNG) using OCR."""
        try:
            import pytesseract
            from PIL import Image
        except ImportError:
            logger.error("pytesseract or Pillow not installed")
            return None, []

        if not _tesseract_available():
            logger.error("Tesseract OCR is not installed or not on PATH")
            raise RuntimeError(
                "Tesseract OCR is not installed. "
                "Please install it from https://github.com/UB-Mannheim/tesseract/wiki "
                "and add it to your system PATH."
            )

        img = Image.open(image_path)
        text = pytesseract.image_to_string(img)
        logger.debug("OCR text from image (%d chars):\n%s", len(text), text[:500])
        semester = self.detect_semester(text)
        subjects = self.extract_subjects(text)
        return semester, subjects

    @staticmethod
    def _ocr_pdf(pdf_path: str) -> str:
        """Extract text from a scanned/image PDF using Tesseract OCR."""
        try:
            import pytesseract
            from PIL import Image
            import io
        except ImportError:
            logger.error("pytesseract or Pillow not installed")
            return ""

        if not _tesseract_available():
            logger.error("Tesseract OCR is not installed or not on PATH")
            raise RuntimeError(
                "Tesseract OCR is not installed. "
                "Please install it from https://github.com/UB-Mannheim/tesseract/wiki "
                "and add it to your system PATH."
            )

        ocr_parts = []

        # Strategy 1: pdf2image (requires poppler) — most reliable
        try:
            from pdf2image import convert_from_path
            pages = convert_from_path(pdf_path, dpi=300)
            for page_img in pages:
                text = pytesseract.image_to_string(page_img)
                if text.strip():
                    ocr_parts.append(text)
            if ocr_parts:
                return "\n".join(ocr_parts)
        except Exception:
            pass

        # Strategy 2: extract embedded XObject images
        try:
            from PyPDF2 import PdfReader

            reader = PdfReader(pdf_path)
            for page in reader.pages:
                resources = page.get("/Resources")
                if not resources:
                    continue
                xobjects = resources.get("/XObject")
                if not xobjects:
                    continue
                xobjects = xobjects.get_object()
                for _name, obj in xobjects.items():
                    o = obj.get_object()
                    if o.get("/Subtype") == "/Image":
                        try:
                            data = o.get_data()
                            img = Image.open(io.BytesIO(data))
                            text = pytesseract.image_to_string(img)
                            if text.strip():
                                ocr_parts.append(text)
                        except Exception:
                            continue
        except Exception:
            pass

        return "\n".join(ocr_parts)

    def parse_docx(self, docx_path: str) -> tuple:
        """Return (semester, subjects) from a DOCX timetable."""
        from docx import Document
        doc = Document(docx_path)
        text_parts = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    text_parts.append(cell.text)
        full_text = "\n".join(text_parts)
        semester = self.detect_semester(full_text)
        subjects = self.extract_subjects(full_text)
        return semester, subjects

    def parse_docx_multi(self, docx_path: str) -> dict:
        """Return {semester: [Subject]} from a multi-semester DOCX."""
        from docx import Document
        from lxml import etree

        doc = Document(docx_path)
        body = doc.element.body

        WPARA = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p'
        WTBL = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}tbl'

        result = {}
        current_sem = None

        for child in body:
            if child.tag == WPARA:
                text = child.text or ""
                for t_elem in child.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t'):
                    text += (t_elem.text or "")
                detected = self.detect_semester(text)
                if detected:
                    current_sem = detected

            elif child.tag == WTBL and current_sem is not None:
                WTC = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}tc'
                WT = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t'
                cell_texts = []
                for tc in child.iter(WTC):
                    cell_text = ""
                    for t_elem in tc.iter(WT):
                        cell_text += (t_elem.text or "")
                    cell_texts.append(cell_text)
                table_text = "\n".join(cell_texts)
                subjects = self.extract_subjects(table_text)
                if subjects:
                    result[current_sem] = subjects

        return result
