import unittest
import os
from datetime import date
from engine.scheduler import ExamSlot
from parsers.timetable_parser import Subject
from renderer.image_generator import TimetableImageGenerator, _display_exam_title


class TestImageGenerator(unittest.TestCase):
    """Tests for the exam timetable image generator."""

    def setUp(self):
        self.generator = TimetableImageGenerator()
        self.slots = [
            ExamSlot(date(2026, 11, 3), "9.15 to 10.45 AM",
                     Subject("Probability and Statistics", "1BMAT301A")),
            ExamSlot(date(2026, 11, 3), "1.45 to 3.15 PM",
                     Subject("Object Oriented Programming with Java", "1BCY302")),
            ExamSlot(date(2026, 11, 4), "9.15 to 10.45 AM",
                     Subject("Operating System and Linux System Programming", "1BCY303")),
            ExamSlot(date(2026, 11, 4), "1.45 to 3.15 PM",
                     Subject("Data Structures and Applications", "1BCY304")),
            ExamSlot(date(2026, 11, 5), "9.15 to 10.45 AM",
                     Subject("Digital Design and Computer Architecture", "1BCY305")),
        ]
        self.output_path = "/tmp/test_timetable.png"

    def tearDown(self):
        if os.path.exists(self.output_path):
            os.remove(self.output_path)

    def test_second_internal_title_uses_official_cia_test_ii_label(self):
        self.assertEqual(
            _display_exam_title("Second Internal Assessment Test"),
            "Continuous Internal Assessment Test-II",
        )

    def test_first_and_third_internal_titles_are_distinguished(self):
        self.assertEqual(
            _display_exam_title("First Internal Assessment Test"),
            "Continuous Internal Assessment Test-I",
        )
        self.assertEqual(
            _display_exam_title("Third Internal Assessment Test"),
            "Continuous Internal Assessment Test-III",
        )

    def test_generates_image_file(self):
        self.generator.generate(
            slots=self.slots,
            semester=3,
            exam_type="Continuous Internal Assessment Test-I",
            month_year="November 2026",
            department="Computer Science and Engineering (Cyber Security)",
            output_path=self.output_path,
        )
        self.assertTrue(os.path.exists(self.output_path))

    def test_image_has_reasonable_size(self):
        self.generator.generate(
            slots=self.slots,
            semester=3,
            exam_type="Continuous Internal Assessment Test-I",
            month_year="November 2026",
            department="Computer Science and Engineering (Cyber Security)",
            output_path=self.output_path,
        )
        file_size = os.path.getsize(self.output_path)
        self.assertGreater(file_size, 1000)  # at least 1KB

    def test_returns_image_bytes(self):
        img_bytes = self.generator.generate(
            slots=self.slots,
            semester=3,
            exam_type="Continuous Internal Assessment Test-I",
            month_year="November 2026",
            department="Computer Science and Engineering (Cyber Security)",
            output_path=self.output_path,
        )
        self.assertIsNotNone(img_bytes)
        self.assertGreater(len(img_bytes), 0)

    def test_handles_empty_slots(self):
        img_bytes = self.generator.generate(
            slots=[],
            semester=3,
            exam_type="CIE-I",
            month_year="November 2026",
            department="CSE",
            output_path=self.output_path,
        )
        self.assertTrue(os.path.exists(self.output_path))

    def test_note_added_when_provided(self):
        """When a note is provided, the image should still generate successfully."""
        note = "For Open Elective subject, students are requested to contact the Course Coordinator."
        img_bytes = self.generator.generate(
            slots=self.slots,
            semester=3,
            exam_type="CIE-I",
            month_year="November 2026",
            department="CSE",
            output_path=self.output_path,
            note=note,
        )
        self.assertTrue(os.path.exists(self.output_path))
        self.assertGreater(len(img_bytes), 0)


if __name__ == "__main__":
    unittest.main()
