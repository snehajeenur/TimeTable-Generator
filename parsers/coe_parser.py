"""Parse COE (Controller of Examinations) Guidelines documents.

Extracts: semesters, exam dates, time slots, exam type, special instructions,
and college name from raw text (extracted from PDF upstream).
"""

import re
from dataclasses import dataclass, field
from datetime import date
from typing import List, Optional


ROMAN_TO_INT = {
    "I": 1, "II": 2, "III": 3, "IV": 4, "V": 5,
    "VI": 6, "VII": 7, "VIII": 8,
}

ORDINAL_TO_INT = {
    "1st": 1, "2nd": 2, "3rd": 3, "4th": 4, "5th": 5,
    "6th": 6, "7th": 7, "8th": 8,
}

MONTH_MAP = {
    "january": 1, "february": 2, "march": 3, "april": 4,
    "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4,
    "jun": 6, "jul": 7, "aug": 8, "sep": 9, "sept": 9,
    "oct": 10, "nov": 11, "dec": 12,
}


@dataclass
class COEData:
    """Structured data extracted from a COE guidelines document."""
    semesters: List[int] = field(default_factory=list)
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    time_slots: List[str] = field(default_factory=list)
    # Max courses per day stated in the COE ("Two courses per day"). None when
    # the COE does not say, in which case every time slot of the day is used.
    courses_per_day: Optional[int] = None
    exam_type: str = ""
    special_instructions: List[str] = field(default_factory=list)
    college_name: str = ""
    raw_text: str = ""


class COEParser:
    """Extract structured exam metadata from COE guideline text."""

    def parse_text(self, text: str) -> COEData:
        data = COEData(raw_text=text)
        if not text.strip():
            return data
        # Normalize multiple spaces (common in PDF-extracted text)
        text = re.sub(r"  +", " ", text)
        data.semesters = self._detect_semesters(text)
        data.start_date, data.end_date = self._extract_dates(text)
        data.time_slots = self._extract_time_slots(text)
        data.courses_per_day = self._extract_courses_per_day(text)
        data.exam_type = self._extract_exam_type(text)
        data.special_instructions = self._extract_special_instructions(text)
        data.college_name = self._extract_college_name(text)
        return data

    def parse_pdf(self, pdf_path: str) -> COEData:
        from PyPDF2 import PdfReader
        reader = PdfReader(pdf_path)
        text_parts = []
        for page in reader.pages:
            page_text = page.extract_text()
            if page_text:
                text_parts.append(page_text)
        extracted_text = "\n".join(text_parts)
        data = self.parse_text(extracted_text)

        # Prefer OCR for dates and time slots when available. Some digitally
        # generated COE PDFs contain overlapping/obsolete hidden text layers;
        # PyPDF2 can read those values even though they are not visible on page.
        try:
            from pdf2image import convert_from_path
            import pytesseract
            images = convert_from_path(pdf_path, first_page=1, last_page=1, dpi=250)
            if images:
                visible_text = pytesseract.image_to_string(images[0])
                visible_data = self.parse_text(visible_text)
                if visible_data.start_date and visible_data.end_date:
                    data.start_date = visible_data.start_date
                    data.end_date = visible_data.end_date
                if visible_data.time_slots:
                    data.time_slots = visible_data.time_slots
                if visible_data.semesters:
                    # Union, not replace: OCR can drop a semester from a list
                    # such as "III, V and VII", and a partial read must never
                    # shrink the set detected from the text layer.
                    data.semesters = sorted(
                        set(data.semesters) | set(visible_data.semesters)
                    )
                if visible_data.courses_per_day:
                    data.courses_per_day = visible_data.courses_per_day
                if visible_data.exam_type:
                    data.exam_type = visible_data.exam_type
                if visible_data.special_instructions:
                    data.special_instructions = visible_data.special_instructions
        except Exception:
            # OCR is an enhancement, not a requirement. Keep text extraction
            # results if Tesseract or Poppler is unavailable.
            pass

        return data

    # --- semester detection ---

    # One semester token: a roman numeral (I..VIII) or a number/ordinal (3, 3rd).
    _SEM_TOKEN = r"(?:VIII|VII|VI|IV|V|III|II|I|\d{1,2}(?:st|nd|rd|th)?)"
    _SEM_WORD = r"sem(?:ester)?s?"
    # One list element: a token, optionally followed by the word "Sem(ester)".
    _SEM_ELEM = rf"{_SEM_TOKEN}(?:\s*{_SEM_WORD}\b)?"
    # Separators allowed between elements: "," "&" "/" "+" "and" (any mix,
    # e.g. "III, V and VII" or "3rd, 5th & 7th").
    _SEM_SEP = r"(?:\s*,\s*(?:and\s+|&\s*)?|\s*[&/+]\s*|\s+and\s+)"

    def _detect_semesters(self, text: str) -> List[int]:
        """Return every semester named in the text (sorted, unique).

        Handles a single semester ("UG : V Semester", "7th sem") as well as
        lists ("UG : III, V and VII Semester", "III/V/VII SEM",
        "3rd, 5th & 7th semester", "III Sem, V Sem and VII Sem"). Earlier
        versions only looked at the one token directly before the word
        "Semester", so a list collapsed to its last (highest) semester.
        """
        found = set()

        # A list of 1+ semester tokens that ends with the word "Sem(ester)".
        # Earlier elements may or may not repeat the word.
        list_pat = re.compile(
            rf"(?<![A-Za-z0-9])"
            rf"(?P<list>{self._SEM_ELEM}(?:{self._SEM_SEP}{self._SEM_ELEM})*)"
            rf"(?![A-Za-z0-9])",
            re.IGNORECASE,
        )
        token_pat = re.compile(rf"(?<![A-Za-z0-9]){self._SEM_TOKEN}(?![A-Za-z0-9])",
                               re.IGNORECASE)
        word_pat = re.compile(rf"(?<![A-Za-z]){self._SEM_WORD}(?![A-Za-z])", re.IGNORECASE)

        for m in list_pat.finditer(text):
            chunk = m.group("list")
            # Only accept lists that actually mention "Sem"/"Semester";
            # this keeps dates such as "3rd - 5th Nov" from being read as semesters.
            if not word_pat.search(chunk):
                continue
            for tok in token_pat.findall(chunk):
                value = self._semester_value(tok)
                if value:
                    found.add(value)

        return sorted(found)

    @staticmethod
    def _semester_value(token: str) -> Optional[int]:
        token = token.strip().upper()
        if token in ROMAN_TO_INT:
            return ROMAN_TO_INT[token]
        digits = re.match(r"(\d{1,2})", token)
        if digits:
            value = int(digits.group(1))
            if 1 <= value <= 8:
                return value
        return None

    # --- date extraction ---

    def _extract_dates(self, text: str) -> tuple:
        # Pattern: "3rd - 5th Nov 2026" or "3rd– 5th Nov 2026"
        range_pat = re.compile(
            r"(\d{1,2})\s*[A-Za-z™]{0,3}\s*[\-\u2013\u2014]\s*"
            r"(\d{1,2})\s*[A-Za-z™]{0,3}\s+([A-Za-z]+)\s+(\d{4})",
            re.IGNORECASE,
        )
        m = range_pat.search(text)
        if m:
            day1, day2, month_str, year_str = (
                int(m.group(1)), int(m.group(2)),
                m.group(3).lower(), int(m.group(4)),
            )
            month = MONTH_MAP.get(month_str)
            if month:
                try:
                    return date(year_str, month, day1), date(year_str, month, day2)
                except ValueError:
                    pass

        # Pattern: "28th September 2026 to 30th September 2026"
        range_pat2 = re.compile(
            r"(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+)\s+(\d{4})\s+to\s+"
            r"(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+)\s+(\d{4})",
        )
        m2 = range_pat2.search(text)
        if m2:
            d1, m1_str, y1 = int(m2.group(1)), m2.group(2).lower(), int(m2.group(3))
            d2, m2_str, y2 = int(m2.group(4)), m2.group(5).lower(), int(m2.group(6))
            mon1, mon2 = MONTH_MAP.get(m1_str), MONTH_MAP.get(m2_str)
            if mon1 and mon2:
                try:
                    return date(y1, mon1, d1), date(y2, mon2, d2)
                except ValueError:
                    pass

        return None, None

    # --- time slots ---

    def _extract_time_slots(self, text: str) -> List[str]:
        """Extract the two general exam slots from the dated schedule line.

        Some COE PDFs contain an obsolete/hidden text layer in addition to the
        visible text. Prefer the last dated schedule line that contains two
        time ranges; this avoids selecting the earlier duplicated timings.
        Individual subject exceptions (for example Mathematics) are handled
        separately as special instructions.
        """
        time_range = re.compile(
            r"(?P<start>\d{1,2}(?:[.:]\d{1,2})?)\s*(?P<start_meridiem>AM|PM)?"
            r"\s*to\s*"
            r"(?P<end>\d{1,2}(?:[.:]\d{1,2})?)\s*(?P<end_meridiem>AM|PM)",
            re.IGNORECASE,
        )
        date_range = re.compile(
            r"\b\d{1,2}(?:st|nd|rd|th)?\s*[–-]\s*"
            r"\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]+\s+\d{4}\b",
            re.IGNORECASE,
        )

        candidates = []
        for line in text.splitlines():
            if date_range.search(line):
                matches = list(time_range.finditer(line))
                if len(matches) >= 2:
                    candidates.append(matches[:2])

        # Fall back to paired ranges in the whole text for PDFs whose text
        # extraction removes line breaks. Use the final pair, not isolated
        # later exceptions such as a Mathematics-only time.
        if not candidates:
            all_matches = list(time_range.finditer(text))
            if len(all_matches) >= 2:
                candidates = [all_matches[-2:]]

        if not candidates:
            return []

        selected = candidates[-1]
        slots = []
        for match in selected:
            start = match.group("start").replace(":", ".")
            end = match.group("end").replace(":", ".")
            meridiem = match.group("end_meridiem").upper()
            slots.append(f"{start} to {end} {meridiem}")
        return slots

    # --- exam type ---

    def _extract_exam_type(self, text: str) -> str:
        # Check ordinal internal-test names before the generic phrase. Otherwise
        # "Second Internal Assessment Test" is incorrectly truncated to
        # "Internal Assessment Test" by the generic expression below.
        patterns = [
            r"((?:First|Second|Third)\s+Internal\s+Assessment\s+Test(?:\s*[-–]?\s*(?:I{1,3}|IV|[123]))?)",
            r"(Continuous\s+Internal\s+Assessment[\s\-]*(?:Test)?[\s\-]*(?:I{1,3}V?|IV|\d)?)",
            r"(Internal\s+Assessment\s+Test[\s\-]*(?:I{1,3}V?|IV|\d)?)",
            r"(CIE[\s\-]*\d?)",
        ]
        for pat in patterns:
            m = re.search(pat, text, re.IGNORECASE)
            if m:
                return m.group(1).strip()
        return ""

    # --- courses per day ---

    _COUNT_WORDS = {
        "one": 1, "single": 1, "1": 1,
        "two": 2, "double": 2, "2": 2,
        "three": 3, "3": 3,
        "four": 4, "4": 4,
    }

    def _extract_courses_per_day(self, text: str) -> Optional[int]:
        """Return N from phrases like "(Two courses per day)", "one course
        per day", "1 subject a day", "2 papers/day". None if not stated."""
        pat = re.compile(
            r"\b(one|single|two|double|three|four|[1-4])\s*"
            r"(?:course|subject|paper|exam|test)s?\s*"
            r"(?:per|a|each|every|/)\s*(?:day|date)\b",
            re.IGNORECASE,
        )
        matches = list(pat.finditer(text))
        if not matches:
            return None
        # Hidden/duplicated text layers: trust the last statement.
        return self._COUNT_WORDS.get(matches[-1].group(1).lower())

    # --- special instructions ---

    def _extract_special_instructions(self, text: str) -> List[str]:
        """Subject-specific placement rules, e.g.
        "Mathematics subject (1BMAT301A/B/C/D) on 3rd Nov 2026, 9.15-10.45 AM".

        Returns an empty list when the COE has no such rule.
        """
        instructions = []
        # The tail runs to the end of the line / sentence. A "." only ends it
        # when it is NOT a decimal point inside a time such as "9.15" (the old
        # [^.\n]+ cut the rule off at "...2026, 9").
        subject_pat = re.compile(
            r"([A-Za-z]+\s+subject\s*\([^)]+\)\s+on\s+(?:[^.\n]|\.(?=\d))+)",
            re.IGNORECASE,
        )
        for m in subject_pat.finditer(text):
            instr = m.group(1).strip().rstrip(" ,;:")
            if instr not in instructions:
                instructions.append(instr)
        return instructions

    # --- college name ---

    def _extract_college_name(self, text: str) -> str:
        lines = text.strip().split("\n")
        for line in lines:
            cleaned = line.strip()
            if cleaned and len(cleaned) > 10 and cleaned.upper() == cleaned:
                if "COLLEGE" in cleaned.upper() or "UNIVERSITY" in cleaned.upper():
                    return cleaned
        return ""
