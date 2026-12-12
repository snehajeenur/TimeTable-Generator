"""Generate exam timetable images matching the official DSCE circular format.

Output layout (matching the provided example):
  [LOGO]  DAYANANDA SAGAR COLLEGE OF ENGINEERING
          (An Autonomous Institute Affiliated to VTU, Belagavi)
          Shavige Malleshwara Hills, Kumaraswamy Layout, Bengaluru-560078
          Department of <department>

          5th sem Continuous Internal Assessment Test-II
          November 2026

                        Time Table

  +-----------+-----------------------+-----------------------+
  |   Date    | 9.15 am to 10.45 am   | 1.45 pm to 3.15 pm   |
  +-----------+-----------------------+-----------------------+
  | dd-mm-yyyy| Subject Name          | Subject Name          |
  |           | (Code)                | (Code)                |
  ...
  +-----------+-----------------------+-----------------------+
"""

import io
import os
import platform
import textwrap
from collections import OrderedDict
from datetime import date
from typing import List, Optional

from PIL import Image, ImageDraw, ImageFont

from engine.scheduler import ExamSlot

# Path to bundled logo
_ASSETS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets")
_LOGO_PATH = os.path.join(_ASSETS_DIR, "dsce_logo.jpg")


def _ordinal(n: int) -> str:
    """Semester number to ordinal string."""
    if n in (1, 21, 31): return f"{n}st"
    if n in (2, 22, 32): return f"{n}nd"
    if n in (3, 23, 33): return f"{n}rd"
    return f"{n}th"


# --- Font helpers (cross-platform) ---

# Bundled Liberation Serif fonts (metrically identical to Times New Roman)
_BUNDLED_FONTS_DIR = os.path.join(_ASSETS_DIR, "fonts")


def _load_font(size, bold=False, italic=False):
    """Load a serif font to match official DSCE documents.

    Priority order:
    1. Bundled Liberation Serif fonts (ships with the project — works everywhere)
    2. System Times New Roman (macOS / Windows)
    3. Pillow built-in default
    """
    candidates = []

    # 1. Bundled Liberation Serif (always first — guarantees identical output)
    if bold and italic:
        candidates.append(os.path.join(_BUNDLED_FONTS_DIR, "LiberationSerif-BoldItalic.ttf"))
    elif bold:
        candidates.append(os.path.join(_BUNDLED_FONTS_DIR, "LiberationSerif-Bold.ttf"))
    elif italic:
        candidates.append(os.path.join(_BUNDLED_FONTS_DIR, "LiberationSerif-Italic.ttf"))
    else:
        candidates.append(os.path.join(_BUNDLED_FONTS_DIR, "LiberationSerif-Regular.ttf"))

    # 2. System Times New Roman as fallback
    if platform.system() == "Darwin":
        mac_dir = "/System/Library/Fonts/Supplemental"
        if bold and italic:
            candidates.append(f"{mac_dir}/Times New Roman Bold Italic.ttf")
        elif bold:
            candidates.append(f"{mac_dir}/Times New Roman Bold.ttf")
        elif italic:
            candidates.append(f"{mac_dir}/Times New Roman Italic.ttf")
        else:
            candidates.append(f"{mac_dir}/Times New Roman.ttf")
    elif platform.system() == "Windows":
        win_dir = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
        if bold and italic:
            candidates.append(os.path.join(win_dir, "timesbi.ttf"))
        elif bold:
            candidates.append(os.path.join(win_dir, "timesbd.ttf"))
        elif italic:
            candidates.append(os.path.join(win_dir, "timesi.ttf"))
        else:
            candidates.append(os.path.join(win_dir, "times.ttf"))

    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except (OSError, IOError):
            continue
    return ImageFont.load_default()


def _display_exam_title(exam_type: str) -> str:
    """Render ordinal COE names in the college timetable's official style."""
    import re

    value = (exam_type or "").strip()
    ordinal_map = {"first": "I", "second": "II", "third": "III"}
    match = re.search(r"\b(first|second|third)\s+internal\s+assessment\s+test\b", value, re.I)
    if match:
        roman = ordinal_map[match.group(1).lower()]
        return f"Continuous Internal Assessment Test-{roman}"
    return value or "Continuous Internal Assessment Test"


class TimetableImageGenerator:
    """Render an exam timetable as a PNG image."""

    BG = (255, 255, 255)
    BLACK = (0, 0, 0)
    LINE_COLOR = (0, 0, 0)

    WIDTH = 1100
    MARGIN = 60
    TABLE_LEFT = 100
    TABLE_RIGHT = 1000
    ROW_HEIGHT = 65
    HEADER_ROW_HEIGHT = 40

    LOGO_SIZE = 100  # logo rendered at 100x100 px

    def generate(
        self,
        slots: List[ExamSlot],
        semester: int,
        exam_type: str,
        month_year: str,
        department: str,
        output_path: str,
        college_name: str = "DAYANANDA SAGAR COLLEGE OF ENGINEERING",
        note: Optional[str] = None,
        logo_path: Optional[str] = None,
    ) -> bytes:
        rows = self._group_by_date(slots)
        time_slot_labels = self._get_time_slot_labels(slots)

        # Fonts
        f_college = _load_font(26, bold=True)
        f_subtitle = _load_font(14, italic=True)
        f_address = _load_font(14, italic=True)
        f_dept = _load_font(17, bold=True)
        f_exam_title = _load_font(16, bold=True)
        f_month = _load_font(15)
        f_timetable_label = _load_font(22, bold=True)
        f_table_header = _load_font(15, bold=True)
        f_table_cell = _load_font(14)
        f_note = _load_font(12, italic=True)
        f_footer = _load_font(14, bold=True)

        # Calculate image height
        num_data_rows = max(len(rows), 1)
        header_height = 240
        table_height = self.HEADER_ROW_HEIGHT + num_data_rows * self.ROW_HEIGHT + 4
        note_text = textwrap.fill(f"***Note: {note}", width=90) if note else ""
        note_lines = note_text.count("\n") + 1 if note else 0
        note_height = (note_lines * 16 + 30) if note else 0
        footer_height = 80
        total_height = header_height + table_height + note_height + footer_height

        img = Image.new("RGB", (self.WIDTH, total_height), self.BG)
        draw = ImageDraw.Draw(img)

        # --- Logo ---
        logo_file = logo_path or _LOGO_PATH
        logo_right_edge = self.MARGIN  # default if no logo
        try:
            logo_img = Image.open(logo_file).convert("RGBA")
            logo_img = logo_img.resize((self.LOGO_SIZE, self.LOGO_SIZE), Image.LANCZOS)
            # Place logo at top-left margin area
            logo_x = self.MARGIN
            logo_y = 20
            img.paste(logo_img, (logo_x, logo_y), logo_img)
            logo_right_edge = logo_x + self.LOGO_SIZE + 15
        except (OSError, IOError):
            logo_right_edge = self.MARGIN

        # --- Header text (to the right of logo, centered in remaining space) ---
        text_area_left = logo_right_edge
        text_area_right = self.WIDTH - self.MARGIN
        text_center_x = (text_area_left + text_area_right) // 2

        y = 22

        # College name
        y = self._draw_centered_in_range(draw, college_name, f_college, y, text_area_left, text_area_right)
        y += 2

        # Subtitle
        y = self._draw_centered_in_range(
            draw, "(An Autonomous Institute Affiliated to VTU, Belagavi)",
            f_subtitle, y, text_area_left, text_area_right,
        )
        y += 1

        # Address
        y = self._draw_centered_in_range(
            draw, "Shavige Malleshwara Hills, Kumaraswamy Layout, Bengaluru-560078",
            f_address, y, text_area_left, text_area_right,
        )
        y += 4

        # Department
        y = self._draw_centered_in_range(
            draw, f"Department of {department}",
            f_dept, y, text_area_left, text_area_right,
        )

        # --- Exam title (full width centered) ---
        y += 16
        sem_label = _ordinal(semester)
        # Draw "5th" with superscript-like "th"
        display_exam_type = _display_exam_title(exam_type)
        exam_title_text = f"{sem_label} sem {display_exam_type}"
        y = self._draw_centered_full(draw, exam_title_text, f_exam_title, y)
        y += 2
        y = self._draw_centered_full(draw, month_year, f_month, y)

        # --- "Time Table" label ---
        y += 20
        y = self._draw_centered_full(draw, "Time Table", f_timetable_label, y)
        y += 18

        # --- Table ---
        col_widths = self._compute_col_widths(len(time_slot_labels))

        # Header row (bold text, underlined style, no background color)
        header_labels = ["Date"] + [self._format_time_label(ts) for ts in time_slot_labels]
        self._draw_table_row(
            draw, y, col_widths, header_labels,
            f_table_header, row_height=self.HEADER_ROW_HEIGHT, is_header=True,
        )
        y += self.HEADER_ROW_HEIGHT

        # Data rows
        if rows:
            for exam_date, day_slots in rows.items():
                cells = [exam_date.strftime("%d-%m-%Y")]
                for ts_label in time_slot_labels:
                    matched = day_slots.get(ts_label, None)
                    if matched:
                        cells.append(f"{matched.subject.name}\n({matched.subject.code})")
                    else:
                        cells.append("")
                self._draw_table_row(
                    draw, y, col_widths, cells,
                    f_table_cell, row_height=self.ROW_HEIGHT,
                )
                y += self.ROW_HEIGHT
        else:
            cells = ["No subjects scheduled"] + [""] * len(time_slot_labels)
            self._draw_table_row(
                draw, y, col_widths, cells,
                f_table_cell, row_height=self.ROW_HEIGHT,
            )
            y += self.ROW_HEIGHT

        # --- Note ---
        if note:
            y += 14
            draw.text((self.TABLE_LEFT, y), note_text, fill=self.BLACK, font=f_note)
            y += note_lines * 16 + 4

        # --- Footer ---
        y += 24
        draw.text((self.TABLE_LEFT + 20, y), "Test Coordinator", fill=self.BLACK, font=f_footer)
        draw.text((self.TABLE_RIGHT - 60, y), "HOD", fill=self.BLACK, font=f_footer)

        # Save and return
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        img.save(output_path, format="PNG")
        return buf.getvalue()

    # --- PDF export ---

    @staticmethod
    def to_pdf(png_images: List[bytes]) -> bytes:
        """Wrap one or more rendered timetable PNGs into a single A4 PDF
        (one timetable per page). Looks identical to the PNG output."""
        dpi = 150
        page_w, page_h = int(8.27 * dpi), int(11.69 * dpi)  # A4 portrait
        margin = int(0.4 * dpi)
        pages = []
        for data in png_images:
            img = Image.open(io.BytesIO(data)).convert("RGB")
            scale = (page_w - 2 * margin) / img.width
            img = img.resize((page_w - 2 * margin, int(img.height * scale)), Image.LANCZOS)
            page = Image.new("RGB", (page_w, page_h), (255, 255, 255))
            page.paste(img, (margin, margin))
            pages.append(page)
        if not pages:
            return b""
        buf = io.BytesIO()
        pages[0].save(buf, format="PDF", resolution=dpi,
                      save_all=True, append_images=pages[1:])
        return buf.getvalue()

    # --- Layout helpers ---

    def _draw_centered_in_range(self, draw, text, font, y, left, right):
        """Draw text centered between left and right x-coordinates."""
        bbox = draw.textbbox((0, 0), text, font=font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        x = left + (right - left - tw) // 2
        draw.text((x, y), text, fill=self.BLACK, font=font)
        return y + th + 3

    def _draw_centered_full(self, draw, text, font, y):
        """Draw text centered across full image width."""
        bbox = draw.textbbox((0, 0), text, font=font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        x = (self.WIDTH - tw) // 2
        draw.text((x, y), text, fill=self.BLACK, font=font)
        return y + th + 3

    def _group_by_date(self, slots: List[ExamSlot]) -> OrderedDict:
        grouped: OrderedDict = OrderedDict()
        for slot in slots:
            if slot.exam_date not in grouped:
                grouped[slot.exam_date] = {}
            ts_label = self._normalize_time_label(slot.time_slot)
            grouped[slot.exam_date][ts_label] = slot
        return grouped

    def _get_time_slot_labels(self, slots: List[ExamSlot]) -> List[str]:
        labels = []
        seen = set()
        for slot in slots:
            label = self._normalize_time_label(slot.time_slot)
            if label not in seen:
                seen.add(label)
                labels.append(label)
        return labels

    @staticmethod
    def _normalize_time_label(ts: str) -> str:
        return ts.strip()

    @staticmethod
    def _format_time_label(ts: str) -> str:
        """Normalize to lowercase am/pm display format."""
        result = ts.replace("AM", "am").replace("PM", "pm")
        return result

    def _compute_col_widths(self, num_time_cols: int) -> List[int]:
        table_width = self.TABLE_RIGHT - self.TABLE_LEFT
        date_col = 120
        remaining = table_width - date_col
        time_col = remaining // max(num_time_cols, 1)
        return [date_col] + [time_col] * num_time_cols

    def _draw_table_row(
        self, draw, y, col_widths, cells, font,
        row_height=60, is_header=False,
    ):
        x = self.TABLE_LEFT
        for i, (width, text) in enumerate(zip(col_widths, cells)):
            # Cell border (clean black lines, no fill)
            draw.rectangle(
                [(x, y), (x + width, y + row_height)],
                outline=self.LINE_COLOR, width=2,
            )
            # Cell text — centered
            self._draw_cell_text(draw, text, x, y, width, row_height, font, is_header=is_header)
            x += width

    def _draw_cell_text(
        self, draw, text, x, y, width, height, font, is_header=False,
    ):
        if not text:
            return
        lines = text.split("\n")
        line_spacing = 20
        total_text_height = len(lines) * line_spacing
        start_y = y + (height - total_text_height) // 2

        for i, line in enumerate(lines):
            bbox = draw.textbbox((0, 0), line, font=font)
            tw = bbox[2] - bbox[0]
            text_x = x + (width - tw) // 2
            text_y = start_y + i * line_spacing
            draw.text((text_x, text_y), line, fill=self.BLACK, font=font)

            # Keep headings clean and un-underlined, matching the supplied
            # second reference timetable format.
