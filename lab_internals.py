"""Lab Internals tab (Streamlit UI). Called from app.py."""

import base64

import streamlit as st
import streamlit.components.v1 as components

from renderer.lab_generator import LabTimetableGenerator

_FIELDS = ("datetime", "subject", "code", "batch")


def _init_state():
    if "lab_rows" not in st.session_state:
        st.session_state["lab_rows"] = [0]        # list of row ids
        st.session_state["lab_next_id"] = 1


def _add_row():
    rid = st.session_state["lab_next_id"]
    st.session_state["lab_next_id"] = rid + 1
    st.session_state["lab_rows"].append(rid)


def _remove_row():
    if len(st.session_state["lab_rows"]) > 1:
        rid = st.session_state["lab_rows"].pop()
        for f in _FIELDS:
            st.session_state.pop(f"lab_{f}_{rid}", None)


def _print_button(pngs):
    """Open the browser print dialog with the timetable pages (A4)."""
    imgs = "".join(
        f'<img src="data:image/png;base64,{base64.b64encode(p).decode()}" />' for p in pngs
    )
    html = f"""
    <button onclick="doPrint()" style="padding:8px 18px;font-size:15px;cursor:pointer;
      border:1px solid #ccc;border-radius:6px;background:#fff;">🖨 Print</button>
    <script>
    function doPrint() {{
      var w = window.open('', '_blank');
      w.document.write('<html><head><title>Lab Internals Timetable</title><style>' +
        '@page{{size:A4 portrait;margin:8mm}} body{{margin:0}} ' +
        'img{{width:100%;display:block;page-break-after:always}} ' +
        'img:last-child{{page-break-after:auto}}</style></head><body>' +
        {imgs!r} + '</body></html>');
      w.document.close();
      w.onload = function() {{ w.focus(); w.print(); }};
    }}
    </script>
    """
    components.html(html, height=50)


def render_lab_tab():
    _init_state()
    st.title("Lab Internals Timetable")
    st.caption("Enter every detail manually. The timetable is generated exactly as entered.")

    st.subheader("Examination Details")
    c1, c2 = st.columns(2)
    with c1:
        exam_title = st.text_input("Examination Title", key="lab_title",
                                   placeholder="e.g. 5th Sem Lab Internal")
        department = st.text_input(
            "Department Name", key="lab_dept",
            value="Computer Science and Engineering (Cyber Security)")
    with c2:
        month_year = st.text_input("Month and Year", key="lab_month",
                                   placeholder="e.g. November 2026")
        college = st.text_input("College Name", key="lab_college",
                                value="DAYANANDA SAGAR COLLEGE OF ENGINEERING")

    st.subheader("Timetable Rows")
    h = st.columns([2, 4, 2, 1.5])
    for col, label in zip(h, ["Date and Time", "Subject", "Subject Code", "Batch"]):
        col.markdown(f"**{label}**")

    for rid in st.session_state["lab_rows"]:
        c = st.columns([2, 4, 2, 1.5])
        c[0].text_input("Date and Time", key=f"lab_datetime_{rid}",
                        placeholder="23-11-2026, 2-4 pm", label_visibility="collapsed")
        c[1].text_input("Subject", key=f"lab_subject_{rid}",
                        placeholder="Computer Network and Security Laboratory",
                        label_visibility="collapsed")
        c[2].text_input("Subject Code", key=f"lab_code_{rid}",
                        placeholder="22CY52", label_visibility="collapsed")
        c[3].text_input("Batch", key=f"lab_batch_{rid}",
                        placeholder="A3", label_visibility="collapsed")

    b1, b2, _ = st.columns([1, 1, 4])
    b1.button("➕ Add Row", on_click=_add_row, use_container_width=True)
    b2.button("➖ Remove Row", on_click=_remove_row, use_container_width=True,
              disabled=len(st.session_state["lab_rows"]) <= 1)

    st.divider()
    if st.button("Generate Timetable", type="primary"):
        st.session_state["lab_generate"] = True

    if not st.session_state.get("lab_generate"):
        return

    rows = []
    for rid in st.session_state["lab_rows"]:
        row = {f: st.session_state.get(f"lab_{f}_{rid}", "") for f in _FIELDS}
        if any(v.strip() for v in row.values()):     # skip fully blank rows
            rows.append(row)
    if not rows:
        st.warning("Please enter at least one row.")
        return

    gen = LabTimetableGenerator()
    pngs = gen.generate(rows=rows, exam_title=exam_title, month_year=month_year,
                        department=department, college_name=college)

    st.subheader("Generated Timetable")
    for i, p in enumerate(pngs, 1):
        st.image(p, caption=f"Page {i} of {len(pngs)}" if len(pngs) > 1 else None,
                 use_container_width=True)

    d1, d2, d3 = st.columns([1, 1, 1])
    with d1:
        st.download_button("⬇ Download PDF", data=gen.to_pdf(pngs),
                           file_name="lab_internals_timetable.pdf",
                           mime="application/pdf", use_container_width=True)
    with d2:
        st.download_button("⬇ Download PNG (page 1)", data=pngs[0],
                           file_name="lab_internals_timetable.png",
                           mime="image/png", use_container_width=True)
    with d3:
        _print_button(pngs)
