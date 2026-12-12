import unittest
from parsers.timetable_parser import (
    TimetableParser, Subject, _clean_code, _is_lab_or_project, _clean_subject_name,
)


class TestTimetableParser(unittest.TestCase):
    """Tests for parsing class timetable documents to extract subjects."""

    def setUp(self):
        self.parser = TimetableParser()
        self.sample_text = (
            "3rd sem Class Timetable\n"
            "Probability and Statistics (1BMAT301A)\n"
            "Object Oriented Programming with Java (1BCY302)\n"
            "Operating System and Linux System Programming (1BCY303)\n"
            "Data Structures and Applications (1BCY304)\n"
            "Digital Design and Computer Architecture (1BCY305)\n"
        )

    def test_extract_subjects_with_codes(self):
        subjects = self.parser.extract_subjects(self.sample_text)
        self.assertEqual(len(subjects), 5)
        self.assertEqual(subjects[0].name, "Probability and Statistics")
        self.assertEqual(subjects[0].code, "1BMAT301A")

    def test_subject_dataclass(self):
        s = Subject(name="Test Subject", code="TEST01")
        self.assertEqual(s.name, "Test Subject")
        self.assertEqual(s.code, "TEST01")

    def test_detect_semester_from_timetable(self):
        semester = self.parser.detect_semester(self.sample_text)
        self.assertEqual(semester, 3)

    def test_5th_sem_subjects(self):
        text = (
            "5th sem Class Timetable\n"
            "Software Engineering (22CY51)\n"
            "Computer Network and Security (22CY52)\n"
            "Essentials of Cyber Security (22CY53)\n"
            "Artificial Intelligence in Cyber Security (22CY551)\n"
            "Research Methodology and IPR (22RM56)\n"
            "Environmental Studies (22ES57)\n"
        )
        subjects = self.parser.extract_subjects(text)
        self.assertEqual(len(subjects), 6)
        semester = self.parser.detect_semester(text)
        self.assertEqual(semester, 5)

    def test_7th_sem_subjects(self):
        text = (
            "7th sem Class Timetable\n"
            "Vulnerability Assessment and Penetration Testing (22CY72)\n"
            "Identity and Access Management (22CY73)\n"
            "Cyber Crime and Cyber Forensics (22CY741)\n"
            "Engineering Economics and Management (22HS71A)\n"
        )
        subjects = self.parser.extract_subjects(text)
        self.assertEqual(len(subjects), 4)

    def test_no_subjects_in_text(self):
        subjects = self.parser.extract_subjects("Random text without codes")
        self.assertEqual(subjects, [])

    def test_empty_text(self):
        subjects = self.parser.extract_subjects("")
        self.assertEqual(subjects, [])

    def test_extract_subjects_preserves_order(self):
        subjects = self.parser.extract_subjects(self.sample_text)
        codes = [s.code for s in subjects]
        self.assertEqual(codes, ["1BMAT301A", "1BCY302", "1BCY303", "1BCY304", "1BCY305"])

    def test_handles_multiline_subject_names(self):
        text = "Operating System and Linux System\nProgramming (1BCY303)\n"
        subjects = self.parser.extract_subjects(text)
        self.assertTrue(len(subjects) >= 1)
        self.assertEqual(subjects[0].code, "1BCY303")


class TestCleanCode(unittest.TestCase):
    """Tests for OCR code cleaning."""

    def test_fix_leading_I_to_1(self):
        self.assertEqual(_clean_code("IBCY302"), "1BCY302")
        self.assertEqual(_clean_code("IBCY305"), "1BCY305")
        self.assertEqual(_clean_code("IBCMAT31A"), "1BCMAT31A")
        self.assertEqual(_clean_code("IBCYL306"), "1BCYL306")

    def test_strip_trailing_noise(self):
        self.assertEqual(_clean_code("1BCMAT31A_"), "1BCMAT31A")
        self.assertEqual(_clean_code("1BCY302|"), "1BCY302")
        self.assertEqual(_clean_code("1BCY303_ "), "1BCY303")

    def test_fix_O_to_0_in_digits(self):
        self.assertEqual(_clean_code("1BCY3O2"), "1BCY302")

    def test_normal_code_unchanged(self):
        self.assertEqual(_clean_code("1BCY302"), "1BCY302")
        self.assertEqual(_clean_code("22CY51"), "22CY51")
        self.assertEqual(_clean_code("1BMAT301A"), "1BMAT301A")


class TestIsLabOrProject(unittest.TestCase):
    """Tests for lab/project code detection."""

    def test_lab_codes_detected(self):
        self.assertTrue(_is_lab_or_project("1BCYL306"))
        self.assertTrue(_is_lab_or_project("1BCYL307A"))

    def test_project_codes_detected(self):
        self.assertTrue(_is_lab_or_project("1BCP308"))

    def test_theory_codes_not_flagged(self):
        self.assertFalse(_is_lab_or_project("1BCY302"))
        self.assertFalse(_is_lab_or_project("1BCY303"))
        self.assertFalse(_is_lab_or_project("1BCY304"))
        self.assertFalse(_is_lab_or_project("1BCY305"))
        self.assertFalse(_is_lab_or_project("1BMAT301A"))
        self.assertFalse(_is_lab_or_project("22CY51"))
        self.assertFalse(_is_lab_or_project("22CY551"))
        self.assertFalse(_is_lab_or_project("22RM56"))

    def test_cyber_security_theory_not_excluded(self):
        """Cyber Security theory subjects must NOT be excluded."""
        self.assertFalse(_is_lab_or_project("22CY53"))
        self.assertFalse(_is_lab_or_project("22CY72"))
        self.assertFalse(_is_lab_or_project("22CY741"))


class TestCleanSubjectName(unittest.TestCase):
    """Tests for subject name cleaning."""

    def test_remove_trailing_abbreviation(self):
        self.assertEqual(_clean_subject_name("Probability and Statistics (PS)"),
                         "Probability and Statistics")
        self.assertEqual(_clean_subject_name("Data Structures and Applications(DSA)"),
                         "Data Structures and Applications")

    def test_remove_trailing_faculty(self):
        self.assertEqual(_clean_subject_name("Data Structures Laboratory Dr"),
                         "Data Structures Laboratory")
        self.assertEqual(_clean_subject_name("Some Subject Prof. Kumar"),
                         "Some Subject")

    def test_collapse_spaces(self):
        self.assertEqual(_clean_subject_name("Operating   System   Programming"),
                         "Operating System Programming")


class TestOCRTableExtraction(unittest.TestCase):
    """Tests for OCR table pattern extraction."""

    def test_ocr_table_with_real_ocr_text(self):
        """Simulate the actual OCR output from the 3rd sem timetable."""
        ocr_text = (
            "Code Course Name Faculty Code Course Name Faculty\n"
            "1BCMAT31A_ | Probability and Statistics (PS) Dr. K V Nagmani "
            "IBCY305 Architecture (DDCA) Dr. Pallavi Kulkarni\n"
            "IBCY302 Object Oriented Programming with Java(OPJ) Dr. Rakshitha Kiran P "
            "IBCYL306 Data Structures Laboratory Dr. Mohd. Tajuddin\n"
            "1BCY303 Operating System & Linux System Programming (OS) | Padmavathi S "
            "IBCYL307A_| Cyber Security and its Applications | Nida Afreen Rizvi\n"
            "1BCY304 Data Structures and Applications(DSA) Dr. Mohd. Tajuddin "
            "1 BCP308 ioe ) / Societal Project Dr. Vinod HC\n"
        )
        subjects = self.parser.extract_subjects(ocr_text)
        codes = {s.code for s in subjects}
        # Must include all theory subjects
        self.assertIn("1BCMAT31A", codes)
        self.assertIn("1BCY302", codes)
        self.assertIn("1BCY303", codes)
        self.assertIn("1BCY304", codes)
        # Must exclude lab/project
        self.assertNotIn("1BCYL306", codes)
        self.assertNotIn("1BCYL307A", codes)
        self.assertNotIn("1BCP308", codes)

    def test_no_duplicates(self):
        text = (
            "Probability and Statistics (1BMAT301A)\n"
            "1BMAT301A Probability and Statistics (PS)\n"
        )
        subjects = self.parser.extract_subjects(text)
        codes = [s.code for s in subjects]
        self.assertEqual(len(codes), len(set(codes)), "Duplicate codes found")

    def test_excludes_labs_from_standard_pattern(self):
        """Labs should be excluded even from the standard Subject Name (CODE) pattern."""
        text = (
            "Data Structures Laboratory (1BCYL306)\n"
            "Cyber Security Lab (1BCYL307A)\n"
            "Data Structures and Applications (1BCY304)\n"
        )
        subjects = self.parser.extract_subjects(text)
        codes = {s.code for s in subjects}
        self.assertIn("1BCY304", codes)
        self.assertNotIn("1BCYL306", codes)
        self.assertNotIn("1BCYL307A", codes)

    def setUp(self):
        self.parser = TimetableParser()


class TestSemesterDetection(unittest.TestCase):
    """Tests for semester detection from various text formats."""

    def setUp(self):
        self.parser = TimetableParser()

    def test_ordinal_format(self):
        self.assertEqual(self.parser.detect_semester("3rd sem"), 3)
        self.assertEqual(self.parser.detect_semester("5th semester"), 5)

    def test_roman_format(self):
        self.assertEqual(self.parser.detect_semester("III sem"), 3)
        self.assertEqual(self.parser.detect_semester("V semester"), 5)

    def test_colon_format(self):
        self.assertEqual(self.parser.detect_semester("SEMESTER: 3"), 3)
        self.assertEqual(self.parser.detect_semester("SEMESTER:3"), 3)

    def test_no_semester(self):
        self.assertIsNone(self.parser.detect_semester("Random text"))


class TestMultiSemesterPdfText(unittest.TestCase):
    """One document listing several semesters must be split per semester."""

    TEXT = (
        "3rd Semester Subjects\n"
        "1BMAT301A | Probability and Statistics\n"
        "1BCY302 | Object Oriented Programming with Java\n"
        "5th Semester Subjects\n"
        "22CY51 | Software Engineering\n"
        "22CY52 | Computer Network and Security\n"
        "7th Semester Subjects\n"
        "22CY72 | Vulnerability Assessment and Penetration Testing\n"
        "22**75* | Open elective\n"
        "22HS71A | Engineering Economics and Management\n"
    )

    def setUp(self):
        self.parser = TimetableParser()

    def test_each_semester_gets_only_its_own_subjects(self):
        result = self.parser.parse_text_multi(self.TEXT)
        self.assertEqual(sorted(result), [3, 5, 7])
        self.assertEqual([s.code for s in result[3]], ["1BMAT301A", "1BCY302"])
        self.assertEqual([s.code for s in result[5]], ["22CY51", "22CY52"])
        self.assertEqual(
            [s.code for s in result[7]], ["22CY72", "22**75*", "22HS71A"]
        )

    def test_placeholder_open_elective_code_is_kept(self):
        result = self.parser.parse_text_multi(self.TEXT)
        self.assertIn(("22**75*", "Open elective"),
                      [(s.code, s.name) for s in result[7]])

    def test_roman_headings_are_split_too(self):
        text = "III Semester\n1BCY302 | OOP with Java\nV SEM\n22CY51 | Software Engineering\n"
        result = self.parser.parse_text_multi(text)
        self.assertEqual(sorted(result), [3, 5])

    def test_single_semester_text_is_not_split(self):
        text = "5th Semester Time Table\nSoftware Engineering (22CY51)\n"
        self.assertEqual(self.parser.split_by_semester(text), {})
        self.assertEqual(self.parser.parse_text_multi(text), {})

    def test_header_row_is_not_a_subject(self):
        text = ("3rd Semester\nCode | Course Name\n1BCY302 | OOP with Java\n"
                "5th Semester\n22CY51 | Software Engineering\n")
        result = self.parser.parse_text_multi(text)
        self.assertEqual([s.code for s in result[3]], ["1BCY302"])


if __name__ == "__main__":
    unittest.main()
