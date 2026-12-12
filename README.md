# Exam Timetable Generator

AI-powered exam timetable generator for Dayananda Sagar College of Engineering.

## Features

- **Automatic semester detection** from COE Guidelines documents (PDF)
- **Class timetable parsing** to extract subjects and codes per semester
- **Smart scheduling** that respects COE constraints (time slots, special subject placement)
- **Image generation** matching the official college circular format
- Supports multiple semesters in a single COE document

## Usage

```bash
pip install -r requirements.txt
streamlit run app.py
```

1. Upload the COE Guidelines PDF
2. Upload the class timetable (PDF/DOCX) with subjects per semester
3. The app auto-detects the semester(s) and generates the exam timetable
4. Download the generated timetable image(s)

## Project Structure

```
exam-timetable-agent/
  app.py                  # Streamlit UI
  parsers/
    coe_parser.py         # Parse COE guidelines PDF
    timetable_parser.py   # Parse class timetable (subjects/codes)
  engine/
    scheduler.py          # Assign subjects to date/slot grid
    semester_detector.py  # Auto-detect semester from COE text
  renderer/
    image_generator.py    # Generate timetable image matching college format
  tests/
    test_coe_parser.py
    test_timetable_parser.py
    test_scheduler.py
    test_semester_detector.py
    test_image_generator.py
```

## Internal Assessment title and output formatting

The COE parser preserves whether the circular says First, Second, or Third
Internal Assessment Test. The renderer displays these in the college timetable
style as `Continuous Internal Assessment Test-I`, `-II`, or `-III`.
Table headings are rendered without underlining. The Streamlit app provides both
PNG and PDF download buttons after generation.

Run the app from this directory:

```bash
pip install -r requirements.txt
streamlit run app.py
```
