import unittest
from parsers.coe_parser import COEParser, COEData


class TestCOEParser(unittest.TestCase):
    """Tests for parsing COE Guidelines documents."""

    def setUp(self):
        self.sample_text = (
            "Date: 27.10.2026\n"
            "UG : III Semester - Guidelines for conducting Second Internal Assessment Test\n"
            "\n"
            "Schedule of Second Internal Assessment test:\n"
            "UG - III SEM : 3rd - 5th Nov 2026.\n"
            "The tests must be conducted in two slots. (Two courses per day)\n"
            "3rd - 5th Nov 2026 - 9.15 to 10.45 AM and 1.45 to 3.15 PM\n"
            "Mathematics subject (1BMAT301A/B/C/D) on 3rd Nov 2026, 9.15-10.45 AM\n"
        )
        self.parser = COEParser()

    def test_detect_single_semester(self):
        result = self.parser.parse_text(self.sample_text)
        self.assertEqual(result.semesters, [3])

    def test_detect_multiple_semesters(self):
        text = (
            "This is to inform all the 3rd and 5th semester students "
            "that Continuous Internal Assessment-I is scheduled."
        )
        result = self.parser.parse_text(text)
        self.assertIn(3, result.semesters)
        self.assertIn(5, result.semesters)

    def test_detect_roman_numeral_semester(self):
        text = "UG : III Semester - Guidelines"
        result = self.parser.parse_text(text)
        self.assertEqual(result.semesters, [3])

    def test_detect_roman_v_semester(self):
        text = "UG V Semester examination schedule"
        result = self.parser.parse_text(text)
        self.assertEqual(result.semesters, [5])

    def test_detect_roman_vii_semester(self):
        text = "UG VII Semester examination"
        result = self.parser.parse_text(text)
        self.assertEqual(result.semesters, [7])

    def test_extract_exam_dates(self):
        result = self.parser.parse_text(self.sample_text)
        self.assertIsNotNone(result.start_date)
        self.assertIsNotNone(result.end_date)
        self.assertEqual(result.start_date.day, 3)
        self.assertEqual(result.start_date.month, 11)
        self.assertEqual(result.end_date.day, 5)
        self.assertEqual(result.end_date.month, 11)

    def test_extract_dates_when_ocr_misreads_ordinal_suffix(self):
        text = 'UG-V SEM: 3rd—5™ Nov 2026.\n3rd—5" Nov 2026 - 9 to 10.30 AM and 2 to 3.30 PM'
        result = self.parser.parse_text(text)
        self.assertEqual(result.start_date.isoformat(), "2026-11-03")
        self.assertEqual(result.end_date.isoformat(), "2026-11-05")

    def test_extract_time_slots(self):
        result = self.parser.parse_text(self.sample_text)
        self.assertEqual(len(result.time_slots), 2)
        self.assertIn("9.15 to 10.45 AM", result.time_slots[0])
        self.assertIn("1.45 to 3.15 PM", result.time_slots[1])


    def test_prefers_latest_dated_time_slots_when_pdf_has_duplicate_text(self):
        text = (
            "UG : V Semester - Guidelines\n"
            "3rd– 5th Nov 2026 - 9.15 to 10.45 AM and 1.45 to 3.15 PM\n"
            "3rd– 5th Nov 2026 - 9 to 10.30 AM and 2 to 3.30 PM\n"
            "Mathematics subject (1BMAT301A/B/C/D) on 3rd Nov 2026, 9.15-10.45 AM\n"
        )
        result = self.parser.parse_text(text)
        self.assertEqual(result.time_slots, ["9 to 10.30 AM", "2 to 3.30 PM"])

    def test_extract_whole_hour_start_times(self):
        text = "3rd– 5th Nov 2026 - 9 to 10.30 AM and 2 to 3.30 PM"
        result = self.parser.parse_text(text)
        self.assertEqual(result.time_slots, ["9 to 10.30 AM", "2 to 3.30 PM"])

    def test_extract_exam_type(self):
        result = self.parser.parse_text(self.sample_text)
        self.assertEqual(result.exam_type, "Second Internal Assessment Test")

    def test_extract_special_instructions(self):
        result = self.parser.parse_text(self.sample_text)
        self.assertTrue(len(result.special_instructions) > 0)
        found_math = any("1BMAT301A" in instr for instr in result.special_instructions)
        self.assertTrue(found_math, "Should detect math subject placement instruction")

    def test_extract_college_name(self):
        text = (
            "DAYANANDA SAGAR COLLEGE OF ENGINEERING\n"
            "(An Autonomous Institute affiliated to VTU)\n"
            "UG : III Semester - Guidelines\n"
            "3rd - 5th Nov 2026 - 9.15 to 10.45 AM and 1.45 to 3.15 PM\n"
        )
        result = self.parser.parse_text(text)
        self.assertIn("DAYANANDA SAGAR", result.college_name)

    def test_empty_text_returns_empty_semesters(self):
        result = self.parser.parse_text("")
        self.assertEqual(result.semesters, [])

    def test_no_semester_in_text(self):
        result = self.parser.parse_text("This is a random document with no semester info.")
        self.assertEqual(result.semesters, [])


class TestMultiSemesterDetection(unittest.TestCase):
    """A COE circular covering several semesters must yield ALL of them,
    not just the highest one (regression: 3, 5 and 7 collapsed to 7)."""

    def setUp(self):
        self.parser = COEParser()

    def _sems(self, heading):
        text = heading + "\n3rd- 5th Nov 2026 - 9 to 10.30 AM and 2 to 3.30 PM\n"
        return self.parser.parse_text(text).semesters

    def test_roman_list_with_and(self):
        self.assertEqual(self._sems("UG : III, V and VII Semester - Guidelines"), [3, 5, 7])

    def test_roman_list_with_ampersand(self):
        self.assertEqual(self._sems("UG : III, V & VII Semester - Guidelines"), [3, 5, 7])

    def test_roman_list_with_slashes(self):
        self.assertEqual(self._sems("UG : III/V/VII Semester - Guidelines"), [3, 5, 7])

    def test_roman_list_before_sem_abbreviation(self):
        self.assertEqual(self._sems("UG - III, V, VII SEM : 3rd- 5th Nov 2026."), [3, 5, 7])

    def test_roman_list_each_with_sem_word(self):
        self.assertEqual(self._sems("III Sem, V Sem and VII Sem"), [3, 5, 7])

    def test_ordinal_list_of_three(self):
        self.assertEqual(self._sems("for the 3rd, 5th and 7th semester students"), [3, 5, 7])

    def test_ordinal_list_with_ampersand(self):
        self.assertEqual(self._sems("3rd, 5th & 7th Semester"), [3, 5, 7])

    def test_two_semesters_still_work(self):
        self.assertEqual(self._sems("UG : III and V Semester"), [3, 5])

    def test_separate_headings_are_all_collected(self):
        self.assertEqual(
            self._sems("UG : III Semester\nUG : V Semester\nUG : VII Semester"), [3, 5, 7]
        )

    def test_single_semesters_unchanged(self):
        for heading, expected in [
            ("UG : V Semester - Guidelines", [5]),
            ("UG : VII Semester - Guidelines", [7]),
            ("UG : VIII Semester", [8]),
            ("UG - IV SEM", [4]),
        ]:
            self.assertEqual(self._sems(heading), expected, heading)

    def test_date_range_is_not_mistaken_for_semesters(self):
        text = "Schedule: 3rd- 5th Nov 2026. Two courses per day."
        self.assertEqual(self.parser.parse_text(text).semesters, [])

    def test_multi_semester_does_not_change_dates_and_slots(self):
        result = self.parser.parse_text(
            "UG : III, V and VII Semester - Guidelines\n"
            "3rd- 5th Nov 2026 - 9 to 10.30 AM and 2 to 3.30 PM\n"
        )
        self.assertEqual(result.start_date.isoformat(), "2026-11-03")
        self.assertEqual(result.end_date.isoformat(), "2026-11-05")
        self.assertEqual(result.time_slots, ["9 to 10.30 AM", "2 to 3.30 PM"])


class TestCoursesPerDay(unittest.TestCase):
    def setUp(self):
        self.parser = COEParser()

    def _cpd(self, line):
        return self.parser.parse_text("UG : III Semester\n" + line).courses_per_day

    def test_two_courses_per_day(self):
        self.assertEqual(self._cpd("The tests must be conducted in two slots. (Two courses per day)"), 2)

    def test_one_course_per_day(self):
        self.assertEqual(self._cpd("(One course per day)"), 1)

    def test_digit_and_variants(self):
        self.assertEqual(self._cpd("1 course per day"), 1)
        self.assertEqual(self._cpd("2 subjects a day"), 2)
        self.assertEqual(self._cpd("only one test per day"), 1)

    def test_absent_is_none(self):
        self.assertIsNone(self._cpd("3rd - 5th Nov 2026 - 9 to 10.30 AM and 2 to 3.30 PM"))


class TestSpecialInstructionNotTruncated(unittest.TestCase):
    def test_decimal_time_is_kept(self):
        text = "Mathematics subject (1BMAT301A/B/C/D) on 3rd Nov 2026, 9.15-10.45 AM\n"
        out = COEParser().parse_text(text).special_instructions
        self.assertEqual(out, ["Mathematics subject (1BMAT301A/B/C/D) on 3rd Nov 2026, 9.15-10.45 AM"])

    def test_trailing_full_stop_removed(self):
        text = "Mathematics subject (1BMAT301A) on 3rd Nov 2026, 9.15-10.45 AM. Next sentence."
        out = COEParser().parse_text(text).special_instructions
        self.assertEqual(out, ["Mathematics subject (1BMAT301A) on 3rd Nov 2026, 9.15-10.45 AM"])

    def test_none_when_absent(self):
        self.assertEqual(COEParser().parse_text("UG : III Semester\n3rd - 5th Nov 2026").special_instructions, [])


if __name__ == "__main__":
    unittest.main()
