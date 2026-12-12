import unittest
from datetime import date
from engine.scheduler import Scheduler, ExamSlot
from parsers.coe_parser import COEData
from parsers.timetable_parser import Subject


class TestScheduler(unittest.TestCase):
    """Tests for the exam timetable scheduling engine."""

    def setUp(self):
        self.scheduler = Scheduler()
        self.coe_data = COEData(
            semesters=[3],
            start_date=date(2026, 11, 3),
            end_date=date(2026, 11, 5),
            time_slots=["9.15 to 10.45 AM", "1.45 to 3.15 PM"],
            exam_type="Second Internal Assessment Test",
            special_instructions=[
                "Mathematics subject (1BMAT301A/B/C/D) on 3rd Nov 2026, 9.15-10.45 AM"
            ],
            college_name="DAYANANDA SAGAR COLLEGE OF ENGINEERING",
        )
        self.subjects = [
            Subject("Probability and Statistics", "1BMAT301A"),
            Subject("Object Oriented Programming with Java", "1BCY302"),
            Subject("Operating System and Linux System Programming", "1BCY303"),
            Subject("Data Structures and Applications", "1BCY304"),
            Subject("Digital Design and Computer Architecture", "1BCY305"),
        ]

    def test_schedule_returns_exam_slots(self):
        slots = self.scheduler.schedule(self.coe_data, self.subjects)
        self.assertIsInstance(slots, list)
        self.assertTrue(all(isinstance(s, ExamSlot) for s in slots))

    def test_all_subjects_scheduled(self):
        slots = self.scheduler.schedule(self.coe_data, self.subjects)
        scheduled_codes = {s.subject.code for s in slots}
        expected_codes = {s.code for s in self.subjects}
        self.assertEqual(scheduled_codes, expected_codes)

    def test_two_subjects_per_day(self):
        slots = self.scheduler.schedule(self.coe_data, self.subjects)
        from collections import Counter
        day_counts = Counter(s.exam_date for s in slots)
        for d, count in day_counts.items():
            self.assertLessEqual(count, 2)

    def test_math_placed_first_day_morning(self):
        """Math must be on 3rd Nov, morning slot per special instructions."""
        slots = self.scheduler.schedule(self.coe_data, self.subjects)
        math_slot = next(s for s in slots if "1BMAT301" in s.subject.code)
        self.assertEqual(math_slot.exam_date, date(2026, 11, 3))
        self.assertIn("AM", math_slot.time_slot)

    def test_dates_within_range(self):
        slots = self.scheduler.schedule(self.coe_data, self.subjects)
        for slot in slots:
            self.assertGreaterEqual(slot.exam_date, self.coe_data.start_date)
            self.assertLessEqual(slot.exam_date, self.coe_data.end_date)

    def test_odd_number_of_subjects(self):
        """5 subjects, 3 days, 2 slots/day = 6 slots; last day has 1 subject."""
        slots = self.scheduler.schedule(self.coe_data, self.subjects)
        self.assertEqual(len(slots), 5)

    def test_six_subjects_fill_all_slots(self):
        subjects_6 = self.subjects + [Subject("Extra Subject", "1BCY306")]
        slots = self.scheduler.schedule(self.coe_data, subjects_6)
        self.assertEqual(len(slots), 6)

    def test_exam_slot_has_required_fields(self):
        slots = self.scheduler.schedule(self.coe_data, self.subjects)
        for slot in slots:
            self.assertIsNotNone(slot.exam_date)
            self.assertIsNotNone(slot.time_slot)
            self.assertIsNotNone(slot.subject)


class TestCoursesPerDayAndInstructions(unittest.TestCase):
    def _coe(self, cpd, instr=None, end=5):
        return COEData(
            semesters=[3], start_date=date(2026, 11, 3), end_date=date(2026, 11, end),
            time_slots=["9.15 to 10.45 AM", "1.45 to 3.15 PM"], courses_per_day=cpd,
            special_instructions=instr or [],
        )

    def _subs(self, n, math=True):
        subs = [Subject("Probability and Statistics", "1BMAT301A")] if math else []
        subs += [Subject(f"Sub {i}", f"1BCY30{i}") for i in range(2, n + 2 - len(subs) + 0)]
        return subs[:n]

    def test_one_course_per_day(self):
        slots = Scheduler().schedule(self._coe(1), self._subs(3))
        days = [s.exam_date for s in slots]
        self.assertEqual(len(set(days)), 3)           # one per day
        self.assertTrue(all("AM" in s.time_slot for s in slots))

    def test_two_courses_per_day(self):
        slots = Scheduler().schedule(self._coe(2), self._subs(4))
        from collections import Counter
        self.assertEqual(max(Counter(s.exam_date for s in slots).values()), 2)
        self.assertEqual(len({s.exam_date for s in slots}), 2)

    def test_absent_uses_all_slots(self):
        slots = Scheduler().schedule(self._coe(None), self._subs(4))
        self.assertEqual(len({s.exam_date for s in slots}), 2)

    def test_one_per_day_overflow_reported(self):
        sch = Scheduler()
        slots = sch.schedule(self._coe(1), self._subs(5))
        self.assertEqual(len(slots), 3)
        self.assertEqual(len(sch.unscheduled), 2)

    def test_pin_respects_one_per_day(self):
        instr = ["Mathematics subject (1BMAT301A/B/C/D) on 3rd Nov 2026, 9.15-10.45 AM"]
        slots = Scheduler().schedule(self._coe(1, instr), self._subs(3, math=False)[:0] + [
            Subject("Others", "1BCY302"), Subject("Probability", "1BMAT301A"), Subject("More", "1BCY303")])
        math = next(s for s in slots if s.subject.code == "1BMAT301A")
        self.assertEqual(math.exam_date, date(2026, 11, 3))
        self.assertEqual(len({s.exam_date for s in slots}), 3)

    def test_instruction_only_for_matching_semester(self):
        instr = ["Mathematics subject (1BMAT301A/B/C/D) on 3rd Nov 2026, 9.15-10.45 AM"]
        sch = Scheduler()
        self.assertEqual(sch.applicable_instructions(instr, [Subject("Probability", "1BMAT301A")]), instr)
        self.assertEqual(sch.applicable_instructions(instr, [Subject("Other", "22CY51")]), [])
        self.assertEqual(sch.applicable_instructions([], [Subject("Probability", "1BMAT301A")]), [])

    def test_no_instruction_means_no_pinning(self):
        slots = Scheduler().schedule(self._coe(2), [Subject("A", "1BCY302"), Subject("M", "1BMAT301A")])
        self.assertEqual(slots[0].subject.code, "1BCY302")


if __name__ == "__main__":
    unittest.main()
