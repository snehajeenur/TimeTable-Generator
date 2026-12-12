"""Exam Timetable Generator — Streamlit app.

Upload a COE Guidelines PDF and a class timetable file.
The app auto-detects the semester, matches subjects, and generates
an exam timetable image matching the official college circular format.
"""

import io
import logging
import os
import tempfile
from datetime import date

import streamlit as st

logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

from parsers.coe_parser import COEParser, COEData
from parsers.timetable_parser import TimetableParser, Subject
from engine.scheduler import Scheduler
from renderer.image_generator import TimetableImageGenerator


st.set_page_config(
    page_title="Exam Timetable Generator",
    page_icon="📋",
    layout="wide",
)

# --- Section switcher: Internal Assessment | Lab Internals ---
_section = st.radio(
    "Section",
    ["Internal Assessment", "Lab Internals"],
    horizontal=True,
    label_visibility="collapsed",
)
if _section == "Lab Internals":
    from lab_internals import render_lab_tab
    render_lab_tab()
    st.stop()

st.title("Exam Timetable Generator")
st.markdown(
    "Upload the **COE Guidelines PDF** and a **Class Timetable** (PDF/DOCX) "
    "with subjects per semester. The app auto-detects the semester and "
    "generates the exam timetable."
)

# --- Sidebar: Configuration ---
with st.sidebar:
    st.header("Settings")
    department = st.text_input(
        "Department Name",
        value="Computer Science and Engineering (Cyber Security)",
    )
    college_name = st.text_input(
        "College Name",
        value="DAYANANDA SAGAR COLLEGE OF ENGINEERING",
    )
    if st.button("Re-parse uploaded files"):
        for key in ["_coe_id", "_coe_data", "_tt_id", "_all_subjects", "_is_ocr"]:
            st.session_state.pop(key, None)
        st.rerun()

# --- File uploads ---
col1, col2 = st.columns(2)

with col1:
    st.subheader("1. COE Guidelines")
    coe_file = st.file_uploader(
        "Upload COE Guidelines (PDF)",
        type=["pdf"],
        key="coe_upload",
        help="The COE circular that specifies exam dates, time slots, and semester",
    )

with col2:
    st.subheader("2. Class Timetable")
    tt_files = st.file_uploader(
        "Upload Class Timetable(s) (PDF, DOCX, or Image)",
        type=["pdf", "docx", "jpg", "jpeg", "png"],
        key="tt_upload",
        accept_multiple_files=True,
        help=(
            "The class timetable with subject names and codes per semester. "
            "When the COE circular covers several semesters (e.g. 3, 5 and 7), "
            "upload one class timetable per semester, or one DOCX that has all of them."
        ),
    )


# --- Helper: parse files only once per upload (cache in session_state) ---

def _file_id(uploaded_file):
    """Return a stable identifier for an uploaded file."""
    if uploaded_file is None:
        return None
    return (uploaded_file.name, uploaded_file.size)


def _files_id(uploaded_files):
    """Return a stable identifier for a list of uploaded files."""
    if not uploaded_files:
        return None
    return tuple(_file_id(f) for f in uploaded_files)


def _parse_one_timetable(tt_parser, tt_file):
    """Parse a single class-timetable file.

    Returns (subjects_by_semester, is_ocr, ocr_error). A semester key of 0
    means the semester could not be detected from the file.
    """
    tt_ext = tt_file.name.rsplit(".", 1)[-1].lower()
    with tempfile.NamedTemporaryFile(suffix=f".{tt_ext}", delete=False) as tmp:
        tt_file.seek(0)
        tmp.write(tt_file.read())
        tmp_path = tmp.name

    subjects_by_sem = {}
    is_ocr = False
    ocr_error = None

    try:
        if tt_ext in ("jpg", "jpeg", "png"):
            # Image file — run OCR directly
            sem, subjects = tt_parser.parse_image(tmp_path)
            is_ocr = True
            if subjects:
                subjects_by_sem[sem or 0] = subjects
        elif tt_ext == "pdf" and (multi_pdf := tt_parser.parse_pdf_multi(tmp_path)):
            # One PDF that lists several semesters (e.g. 3rd, 5th and 7th):
            # recognise each semester heading and keep its subjects separate.
            subjects_by_sem.update(multi_pdf)
        elif tt_ext == "pdf":
            logger.debug("Parsing PDF timetable: %s", tmp_path)
            sem, subjects = tt_parser.parse_pdf(tmp_path)
            logger.debug("parse_pdf returned sem=%s, %d subjects", sem, len(subjects))
            for s in subjects:
                logger.debug("  Subject: %s (%s)", s.name, s.code)
            if subjects:
                subjects_by_sem[sem or 0] = subjects
                if sem:
                    from PyPDF2 import PdfReader
                    reader = PdfReader(tmp_path)
                    has_text = any(p.extract_text() for p in reader.pages)
                    if not has_text:
                        is_ocr = True
        elif tt_ext == "docx":
            multi = tt_parser.parse_docx_multi(tmp_path)
            if multi:
                subjects_by_sem.update(multi)
            else:
                sem, subjects = tt_parser.parse_docx(tmp_path)
                if subjects:
                    subjects_by_sem[sem or 0] = subjects
    except RuntimeError as e:
        ocr_error = str(e)
        logger.error("OCR error: %s", ocr_error)
    finally:
        os.unlink(tmp_path)

    return subjects_by_sem, is_ocr, ocr_error


def _parse_if_needed():
    """Parse uploaded files only when they change, caching results."""
    coe_id = _file_id(coe_file)
    tt_id = _files_id(tt_files)

    # Re-parse COE only if the file changed
    if coe_id and st.session_state.get("_coe_id") != coe_id:
        coe_parser = COEParser()
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            coe_file.seek(0)
            tmp.write(coe_file.read())
            tmp_path = tmp.name
        st.session_state["_coe_data"] = coe_parser.parse_pdf(tmp_path)
        os.unlink(tmp_path)
        st.session_state["_coe_id"] = coe_id

    # Re-parse class timetables only if the set of files changed
    if tt_id and st.session_state.get("_tt_id") != tt_id:
        tt_parser = TimetableParser()

        all_subjects = {}
        is_ocr = False
        ocr_errors = []

        # Each file can hold one semester (PDF/image) or several (DOCX).
        # Merge them all so 3rd, 5th and 7th sem can be generated together.
        for tt_file in tt_files:
            file_subjects, file_ocr, file_error = _parse_one_timetable(tt_parser, tt_file)
            is_ocr = is_ocr or file_ocr
            if file_error:
                ocr_errors.append(f"{tt_file.name}: {file_error}")
            for sem, subs in file_subjects.items():
                if sem in all_subjects:
                    seen = {x.code for x in all_subjects[sem]}
                    all_subjects[sem].extend(x for x in subs if x.code not in seen)
                else:
                    all_subjects[sem] = list(subs)

        ocr_error = "\n".join(ocr_errors) if ocr_errors else None

        st.session_state["_all_subjects"] = all_subjects
        st.session_state["_is_ocr"] = is_ocr
        st.session_state["_ocr_error"] = ocr_error
        st.session_state["_tt_id"] = tt_id

        # Initialise editable text from parsed subjects (only on new upload)
        for sem, subs in all_subjects.items():
            key = f"_edit_default_{sem}"
            text = "\n".join(f"{s.code} | {s.name}" for s in subs)
            st.session_state[key] = text


# --- Processing ---
if coe_file and tt_files:
    with st.spinner("Parsing documents (may take a moment for scanned PDFs)..."):
        _parse_if_needed()

    coe_data = st.session_state.get("_coe_data")
    all_subjects = st.session_state.get("_all_subjects", {})
    is_ocr = st.session_state.get("_is_ocr", False)
    ocr_error = st.session_state.get("_ocr_error")

    # --- Display parsed info ---
    st.divider()
    st.subheader("Detected Information")

    info_col1, info_col2 = st.columns(2)
    with info_col1:
        st.markdown("**From COE Guidelines:**")
        if coe_data and coe_data.semesters:
            st.write(f"Semester(s): **{', '.join(str(s) for s in coe_data.semesters)}**")
        else:
            st.warning("Could not detect semester from COE document")
        if coe_data and coe_data.start_date and coe_data.end_date:
            st.write(f"Exam dates: **{coe_data.start_date.strftime('%d %b %Y')}** to **{coe_data.end_date.strftime('%d %b %Y')}**")
        if coe_data and coe_data.time_slots:
            st.write(f"Time slots: **{' | '.join(coe_data.time_slots)}**")
        if coe_data and coe_data.courses_per_day:
            n = coe_data.courses_per_day
            st.write(f"Courses per day: **{n}**")
        if coe_data and coe_data.exam_type:
            st.write(f"Exam type: **{coe_data.exam_type}**")

    with info_col2:
        st.markdown("**From Class Timetable:**")
        if ocr_error:
            st.error(ocr_error)
        elif is_ocr:
            st.info("Scanned PDF detected — used OCR. Please verify subjects below.")
        if all_subjects:
            for sem, subs in sorted(all_subjects.items()):
                label = f"Semester {sem}" if sem > 0 else "Unknown semester"
                st.write(f"**{label}:** {len(subs)} subjects")
                for s in subs:
                    st.write(f"  - {s.name} ({s.code})")
        elif not ocr_error:
            st.warning("No subjects found in the uploaded timetable")

    # --- Editable subjects section (always shown) ---
    st.divider()
    st.subheader("Edit / Enter Subjects")
    if all_subjects:
        st.caption(
            "Review and correct subjects below. Add missing ones or fix OCR mistakes. "
            "Format: **CODE | Subject Name** (one per line)."
        )
    else:
        st.caption(
            "Could not auto-detect subjects. Enter them manually below. "
            "Format: **CODE | Subject Name** (one per line)."
        )

    # Determine which semesters to show editors for
    # Show an editor for every semester found in EITHER source, so a semester
    # named in the COE circular but missing from the uploaded class timetables
    # can still be typed in by hand (e.g. 3, 5 and 7 generated together).
    edit_semesters = set(all_subjects.keys())
    if coe_data and coe_data.semesters:
        edit_semesters |= set(coe_data.semesters)
    edit_semesters = sorted(edit_semesters) or [0]

    edited_subjects = {}
    for sem in edit_semesters:
        sem_label = f"Semester {sem}" if sem > 0 else "Unassigned"
        default_key = f"_edit_default_{sem}"
        default_text = st.session_state.get(default_key, "")

        edited_text = st.text_area(
            f"Subjects for {sem_label}",
            value=default_text,
            height=max(150, default_text.count("\n") * 28 + 40),
            key=f"edit_sem_{sem}",
            placeholder="1BMAT301A | Probability and Statistics\n1BCY302 | Object Oriented Programming with Java",
        )

        # Persist edits so they survive re-runs
        st.session_state[default_key] = edited_text

        # Parse edited text back to Subject list
        parsed = []
        for line in edited_text.strip().split("\n"):
            line = line.strip()
            if not line or "|" not in line:
                continue
            parts = line.split("|", 1)
            code = parts[0].strip()
            name = parts[1].strip()
            if code and name:
                parsed.append(Subject(name=name, code=code))
        if parsed:
            edited_subjects[sem] = parsed

    # Use edited subjects for generation
    final_subjects = edited_subjects if edited_subjects else all_subjects

    # --- Generate timetables ---
    if coe_data and coe_data.semesters and final_subjects:
        st.divider()
        st.subheader("Generated Exam Timetables")

        scheduler = Scheduler()
        generator = TimetableImageGenerator()

        if coe_data.start_date:
            month_year = coe_data.start_date.strftime("%B %Y")
        else:
            month_year = ""

        generated_any = False
        generated_images = []  # (sem, png bytes) for the combined PDF
        for sem in coe_data.semesters:
            matched_subjects = final_subjects.get(sem)

            # Subjects whose semester could not be detected (key 0) are only a
            # safe fallback when the COE covers a single semester; with several
            # semesters they would be copied into every timetable.
            if (
                not matched_subjects
                and 0 in final_subjects
                and len(coe_data.semesters) == 1
            ):
                matched_subjects = final_subjects[0]

            if not matched_subjects:
                st.warning(
                    f"No class timetable found for **semester {sem}**. "
                    "Please upload the matching class timetable."
                )
                continue

            slots = scheduler.schedule(coe_data, matched_subjects)

            if not slots:
                st.warning(f"Could not schedule exams for semester {sem}")
                continue

            with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
                tmp_img_path = tmp.name

            img_bytes = generator.generate(
                slots=slots,
                semester=sem,
                exam_type=coe_data.exam_type or "Continuous Internal Assessment Test",
                month_year=month_year,
                department=department,
                output_path=tmp_img_path,
                college_name=college_name,
            )

            st.markdown(f"### Semester {sem}")
            if scheduler.unscheduled:
                st.warning(
                    "Not enough exam days/slots for: "
                    + ", ".join(f"{u.name} ({u.code})" for u in scheduler.unscheduled)
                )
            st.image(img_bytes, caption=f"Semester {sem} Exam Timetable", use_container_width=True)

            # Both formats side by side
            dl_img, dl_pdf, _ = st.columns([1, 1, 3])
            with dl_img:
                st.download_button(
                    label="⬇ Download Image (PNG)",
                    data=img_bytes,
                    file_name=f"exam_timetable_sem{sem}.png",
                    mime="image/png",
                    key=f"dl_png_{sem}",
                    use_container_width=True,
                )
            with dl_pdf:
                st.download_button(
                    label="⬇ Download PDF",
                    data=generator.to_pdf([img_bytes]),
                    file_name=f"exam_timetable_sem{sem}.pdf",
                    mime="application/pdf",
                    key=f"dl_pdf_{sem}",
                    use_container_width=True,
                )
            generated_images.append((sem, img_bytes))

            os.unlink(tmp_img_path)
            generated_any = True

        if len(generated_images) > 1:
            import zipfile
            st.divider()
            st.markdown("**All semesters**")
            all_pdf, all_png, _ = st.columns([1, 1, 3])
            with all_pdf:
                st.download_button(
                    label="⬇ All semesters (PDF)",
                    data=generator.to_pdf([b for _, b in generated_images]),
                    file_name="exam_timetable_all_semesters.pdf",
                    mime="application/pdf",
                    key="dl_all_pdf",
                    use_container_width=True,
                )
            with all_png:
                zbuf = io.BytesIO()
                with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as zf:
                    for sem_no, png in generated_images:
                        zf.writestr(f"exam_timetable_sem{sem_no}.png", png)
                st.download_button(
                    label="⬇ All semesters (PNG zip)",
                    data=zbuf.getvalue(),
                    file_name="exam_timetable_all_semesters_png.zip",
                    mime="application/zip",
                    key="dl_all_png",
                    use_container_width=True,
                )

        if not generated_any:
            st.error(
                "Could not generate any timetable. Ensure the class timetable "
                "matches the semester(s) mentioned in the COE document."
            )

    elif coe_data and not coe_data.semesters:
        st.error("Could not detect semester from the COE document. Please check the uploaded PDF.")
    elif not final_subjects:
        st.error("No subjects to generate timetable. Enter subjects manually above in the format: **CODE | Subject Name**")

elif coe_file:
    st.info("Please upload the class timetable(s) to generate the exam timetable.")
elif tt_files:
    st.info("Please upload the COE Guidelines PDF to generate the exam timetable.")
else:
    st.info("Upload both files above to get started.")

# --- Footer ---
st.divider()
st.caption("Exam Timetable Generator | Automatic Semester Detection from COE Documents")
