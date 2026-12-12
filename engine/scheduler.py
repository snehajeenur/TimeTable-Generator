"""Scheduling engine: assigns subjects to exam date/slot grid per COE rules."""

import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from typing import List, Optional

from parsers.coe_parser import COEData
from parsers.timetable_parser import Subject


@dataclass
class ExamSlot:
    """One exam entry: date + time slot + subject."""
    exam_date: date
    time_slot: str
    subject: Subject


class Scheduler:
    """Assign subjects to date/time-slot grid respecting COE constraints."""

    def __init__(self):
        # Subjects that did not fit in the COE date range (set by schedule()).
        self.unscheduled: List[Subject] = []

    def schedule(self, coe: COEData, subjects: List[Subject]) -> List[ExamSlot]:
        self.unscheduled = []
        if not subjects or not coe.start_date or not coe.end_date:
            return []

        if not coe.time_slots:
            # Do not silently generate a timetable with stale default timings.
            return []
        time_slots = coe.time_slots
        dates = self._generate_dates(coe.start_date, coe.end_date)

        # "One course per day" / "Two courses per day" from the COE. Without
        # such a statement every time slot of the day is used.
        per_day_limit = self._per_day_limit(coe, time_slots)
        day_slots = time_slots[:per_day_limit]

        # Build a flat grid: [(date, slot), ...]
        grid = [(d, ts) for d in dates for ts in day_slots]

        # Special instructions are applied only if the COE actually has them
        # and they name a subject of this semester.
        pinned = self._parse_pinned_subjects(coe.special_instructions, subjects, dates, time_slots)

        # Separate pinned vs remaining subjects
        pinned_codes = {code for code, _, _ in pinned}
        remaining = [s for s in subjects if s.code not in pinned_codes]

        # Reserve pinned slots
        used_slots = set()
        per_day_count = Counter()
        slots: List[ExamSlot] = []
        for code, pin_date, pin_slot in pinned:
            subj = next(s for s in subjects if s.code == code)
            slots.append(ExamSlot(exam_date=pin_date, time_slot=pin_slot, subject=subj))
            used_slots.add((pin_date, pin_slot))
            per_day_count[pin_date] += 1

        # Fill remaining subjects into available grid positions
        for subj in remaining:
            placed = False
            for d, ts in grid:
                if (d, ts) in used_slots or per_day_count[d] >= per_day_limit:
                    continue
                slots.append(ExamSlot(exam_date=d, time_slot=ts, subject=subj))
                used_slots.add((d, ts))
                per_day_count[d] += 1
                placed = True
                break
            if not placed:
                self.unscheduled.append(subj)

        # Sort by date then slot
        slots.sort(key=lambda s: (s.exam_date, time_slots.index(s.time_slot) if s.time_slot in time_slots else 0))
        return slots

    @staticmethod
    def _per_day_limit(coe: COEData, time_slots: List[str]) -> int:
        limit = coe.courses_per_day
        if not limit or limit < 1:
            return len(time_slots)
        return min(limit, len(time_slots))

    def applicable_instructions(
        self, instructions: List[str], subjects: List[Subject]
    ) -> List[str]:
        """Special instructions that concern one of THESE subjects.

        Lets the renderer print e.g. the Mathematics note only on the semester
        that has 1BMAT301A, and print nothing when the COE has no such rule.
        """
        return [
            i for i in instructions
            if self._match_subject(i, subjects) is not None
        ]

    @staticmethod
    def _match_subject(instr: str, subjects: List[Subject]) -> Optional[Subject]:
        code_match = re.search(r"\(([^)]+)\)", instr)
        if not code_match:
            return None
        # "1BMAT301A/B/C/D" -> match any subject whose code starts with the base
        base_code = code_match.group(1).split("/")[0].strip()
        for s in subjects:
            if s.code.startswith(base_code) or base_code.startswith(s.code):
                return s
        return None

    @staticmethod
    def _generate_dates(start: date, end: date) -> List[date]:
        dates = []
        current = start
        while current <= end:
            dates.append(current)
            current += timedelta(days=1)
        return dates

    def _parse_pinned_subjects(
        self,
        instructions: List[str],
        subjects: List[Subject],
        dates: List[date],
        time_slots: List[str],
    ) -> List[tuple]:
        """Extract (subject_code, date, time_slot) from special instructions."""
        pinned = []
        for instr in instructions:
            matched_subj = self._match_subject(instr, subjects)
            if not matched_subj:
                continue

            # Find date in instruction: "on 3rd Nov 2026"
            date_match = re.search(
                r"on\s+(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]+)\s+(\d{4})",
                instr,
            )
            pin_date = None
            if date_match:
                from parsers.coe_parser import MONTH_MAP
                day = int(date_match.group(1))
                month = MONTH_MAP.get(date_match.group(2).lower())
                year = int(date_match.group(3))
                if month:
                    try:
                        pin_date = date(year, month, day)
                    except ValueError:
                        pass

            # Find time slot in instruction ("9.15-10.45 AM" -> morning slot).
            # Match AM/PM only as a time suffix so words like "Examination"
            # are not mistaken for "AM".
            has_am = re.search(r"\d\s*AM\b", instr, re.IGNORECASE)
            has_pm = re.search(r"\d\s*PM\b", instr, re.IGNORECASE)
            pin_slot = None
            if has_am and not has_pm:
                pin_slot = time_slots[0]
            elif has_pm and not has_am:
                pin_slot = time_slots[-1]

            if pin_date and pin_slot and pin_date in dates:
                pinned.append((matched_subj.code, pin_date, pin_slot))

        return pinned
