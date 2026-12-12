"""Lab Internals timetable renderer.

Takes rows entered manually by the teacher and draws a 3-column timetable
(Date and Time | Subject (Code) | Batch) using the same letterhead, logo and
fonts as the Internal Assessment renderer. Nothing is hardcoded or
auto-assigned: the output is exactly what the teacher typed.

Pages are A4-proportioned, so long timetables flow onto extra pages with the
letterhead and table header repeated.
"""

import io
from typing import List, Optional

from PIL import Image, ImageDraw

from renderer.image_generator import _load_font, _LOGO_PATH, TimetableImageGenerator


class LabTimetableGenerator:
    WIDTH = 1100
    HEIGHT = 1556            # 1100 x 1.414 -> A4 portrait proportion
    MARGIN = 60
    TABLE_LEFT = 100
    COL_WIDTHS = [230, 520, 150]   # Date and Time | Subject | Batch (sum 900)
    HEADER_ROW_HEIGHT = 40
    MIN_ROW_HEIGHT = 65
    LINE_H = 20
    PAD = 12
    LOGO_SIZE = 100
    FOOTER_H = 90
    BLACK = (0, 0, 0)

    def __init__(self):
        self.f_college = _load_font(26, bold=True)
        self.f_subtitle = _load_font(14, italic=True)
        self.f_dept = _load_font(17, bold=True)
        self.f_title = _load_font(16, bold=True)
        self.f_month = _load_font(15)
        self.f_tt = _load_font(22, bold=True)
        self.f_head = _load_font(15, bold=True)
        self.f_cell = _load_font(14)
        self.f_footer = _load_font(14, bold=True)
        self._probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))

    # ---------- public ----------
    def generate(
        self,
        rows: List[dict],
        exam_title: str,
        month_year: str,
        department: str,
        college_name: str = "DAYANANDA SAGAR COLLEGE OF ENGINEERING",
        logo_path: Optional[str] = None,
    ) -> List[bytes]:
        """rows: [{'datetime','subject','code','batch'}, ...]. Returns PNG bytes per page."""
        prepared = []
        for r in rows:
            dt = self._wrap((r.get("datetime") or "").strip(), self.f_cell, self.COL_WIDTHS[0])
            subj = (r.get("subject") or "").strip()
            code = (r.get("code") or "").strip()
            sub_lines = self._wrap(subj, self.f_cell, self.COL_WIDTHS[1])
            if code:
                sub_lines += self._wrap(f"({code})", self.f_cell, self.COL_WIDTHS[1])
            batch = self._wrap((r.get("batch") or "").strip(), self.f_cell, self.COL_WIDTHS[2])
            n = max(len(dt), len(sub_lines), len(batch), 1)
            h = max(self.MIN_ROW_HEIGHT, n * self.LINE_H + 2 * self.PAD)
            prepared.append(([dt, sub_lines, batch], h))

        # Paginate by height
        pages, current = [], []
        header_h = self._header_height(college_name, department, exam_title, month_year)
        usable = self.HEIGHT - header_h - self.HEADER_ROW_HEIGHT - 30
        used = 0
        for row in prepared:
            if current and used + row[1] > usable:
                pages.append(current)
                current, used = [], 0
            current.append(row)
            used += row[1]
        pages.append(current)
        # Keep room for signatures on the last page
        if sum(h for _, h in pages[-1]) > usable - self.FOOTER_H and len(pages[-1]) > 1:
            last = pages[-1]
            pages[-1] = last[:-1]
            pages.append(last[-1:])

        out = []
        for i, page_rows in enumerate(pages):
            out.append(self._render_page(
                page_rows, exam_title, month_year, department, college_name,
                logo_path, is_last=(i == len(pages) - 1),
            ))
        return out

    @staticmethod
    def to_pdf(pngs: List[bytes]) -> bytes:
        return TimetableImageGenerator.to_pdf(pngs)

    # ---------- internals ----------
    def _wrap(self, text: str, font, width: int) -> List[str]:
        """Word-wrap text (honouring typed newlines) to the column width."""
        max_w = width - 20
        lines: List[str] = []
        for para in text.split("\n"):
            words, cur = para.split(), ""
            if not words:
                if text:
                    lines.append("")
                continue
            for w in words:
                trial = f"{cur} {w}".strip()
                if self._probe.textlength(trial, font=font) <= max_w:
                    cur = trial
                else:
                    if cur:
                        lines.append(cur)
                    # break very long single words
                    while self._probe.textlength(w, font=font) > max_w and len(w) > 1:
                        k = len(w)
                        while k > 1 and self._probe.textlength(w[:k], font=font) > max_w:
                            k -= 1
                        lines.append(w[:k])
                        w = w[k:]
                    cur = w
            lines.append(cur)
        return lines

    def _header_height(self, college, dept, title, month_year) -> int:
        return 270

    def _center(self, draw, text, font, y, left=0, right=None):
        right = self.WIDTH if right is None else right
        bbox = draw.textbbox((0, 0), text, font=font)
        x = left + (right - left - (bbox[2] - bbox[0])) // 2
        draw.text((x, y), text, fill=self.BLACK, font=font)
        return y + bbox[3] + 3

    def _render_page(self, page_rows, title, month_year, dept, college, logo_path, is_last):
        img = Image.new("RGB", (self.WIDTH, self.HEIGHT), (255, 255, 255))
        d = ImageDraw.Draw(img)

        # Logo + letterhead
        left = self.MARGIN
        try:
            logo = Image.open(logo_path or _LOGO_PATH).convert("RGBA")
            logo = logo.resize((self.LOGO_SIZE, self.LOGO_SIZE), Image.LANCZOS)
            img.paste(logo, (self.MARGIN, 20), logo)
            left = self.MARGIN + self.LOGO_SIZE + 15
        except (OSError, IOError):
            pass
        right = self.WIDTH - self.MARGIN
        y = 22
        y = self._center(d, college, self.f_college, y, left, right) + 2
        y = self._center(d, "(An Autonomous Institute Affiliated to VTU, Belagavi)",
                         self.f_subtitle, y, left, right) + 1
        y = self._center(d, "Shavige Malleshwara Hills, Kumaraswamy Layout, Bengaluru-560078",
                         self.f_subtitle, y, left, right) + 4
        if dept.strip():
            y = self._center(d, f"Department of {dept.strip()}", self.f_dept, y, left, right)

        y = max(y, 20 + self.LOGO_SIZE) + 16
        if title.strip():
            y = self._center(d, title.strip(), self.f_title, y) + 2
        if month_year.strip():
            y = self._center(d, month_year.strip(), self.f_month, y)
        y += 20
        y = self._center(d, "Time Table", self.f_tt, y) + 18

        # Table header
        x0 = self.TABLE_LEFT
        heads = ["Date and Time", "Subject", "Batch"]
        x = x0
        for w, t in zip(self.COL_WIDTHS, heads):
            d.rectangle([(x, y), (x + w, y + self.HEADER_ROW_HEIGHT)], outline=self.BLACK, width=2)
            bb = d.textbbox((0, 0), t, font=self.f_head)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            tx, ty = x + (w - tw) // 2, y + (self.HEADER_ROW_HEIGHT - th) // 2 - 2
            d.text((tx, ty), t, fill=self.BLACK, font=self.f_head)
            d.line([(tx, ty + th + 4), (tx + tw, ty + th + 4)], fill=self.BLACK, width=1)
            x += w
        y += self.HEADER_ROW_HEIGHT

        # Rows
        for cols, h in page_rows:
            x = x0
            for w, lines in zip(self.COL_WIDTHS, cols):
                d.rectangle([(x, y), (x + w, y + h)], outline=self.BLACK, width=2)
                start = y + (h - len(lines) * self.LINE_H) // 2
                for i, ln in enumerate(lines):
                    tw = d.textlength(ln, font=self.f_cell)
                    d.text((x + (w - tw) / 2, start + i * self.LINE_H), ln,
                           fill=self.BLACK, font=self.f_cell)
                x += w
            y += h

        if is_last:
            fy = max(y + 70, self.HEIGHT - 110) if y + 70 < self.HEIGHT - 110 else y + 70
            fy = min(fy, self.HEIGHT - 50)
            d.text((self.TABLE_LEFT + 20, fy), "Test Coordinator", fill=self.BLACK, font=self.f_footer)
            sum_w = sum(self.COL_WIDTHS)
            d.text((self.TABLE_LEFT + sum_w - 60, fy), "HOD", fill=self.BLACK, font=self.f_footer)

        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()
