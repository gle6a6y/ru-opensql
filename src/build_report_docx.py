"""report/report.md → report/report.docx (python-docx, запускать bundled Python).

Поддерживает то же подмножество Markdown: заголовки, абзацы, списки, таблицы,
**жирный**, `код`. Дальше document_convert → PDF.
"""
import os
import re
import sys

from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MD = os.path.join(ROOT, "report", "report.md")
DOCX = os.path.join(ROOT, "report", "report.docx")


def set_run_font(run, size=None, bold=None, name="Times New Roman"):
    run.font.name = name
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = rpr.makeelement(qn("w:rFonts"), {})
        rpr.append(rfonts)
    rfonts.set(qn("w:ascii"), name)
    rfonts.set(qn("w:hAnsi"), name)
    rfonts.set(qn("w:eastAsia"), name)
    rfonts.set(qn("w:cs"), name)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold


def add_inline(par, text, size=None, base_bold=False):
    """Добавляет текст с **жирным** и `кодом` в параграф."""
    # просто ссылки [текст](url) → текст (url)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", text)
    token_re = re.compile(r"(\*\*.+?\*\*|`[^`]+`)")
    for part in token_re.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) >= 4:
            r = par.add_run(part[2:-2])
            set_run_font(r, size=size, bold=True)
        elif part.startswith("`") and part.endswith("`") and len(part) >= 2:
            r = par.add_run(part[1:-1])
            set_run_font(r, size=(size or 10.5) - 1, name="Consolas")
        else:
            r = par.add_run(part)
            set_run_font(r, size=size, bold=base_bold)


def setup(doc):
    st = doc.styles["Normal"]
    st.font.name = "Times New Roman"
    st.font.size = Pt(10.5)
    st.font.color.rgb = RGBColor(0, 0, 0)
    rpr = st.element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = rpr.makeelement(qn("w:rFonts"), {})
        rpr.append(rfonts)
    for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rfonts.set(qn(attr), "Times New Roman")
    st.paragraph_format.space_after = Pt(4)
    st.paragraph_format.line_spacing = 1.12
    for name, size, before in (("Heading 1", 17, 0), ("Heading 2", 13, 12), ("Heading 3", 11.5, 8)):
        hs = doc.styles[name]
        hs.font.name = "Times New Roman"
        hs.font.size = Pt(size)
        hs.font.bold = True
        hs.font.color.rgb = RGBColor(0, 0, 0)
        hs.paragraph_format.space_before = Pt(before)
        hs.paragraph_format.space_after = Pt(4)
        hs.paragraph_format.keep_with_next = True
        rpr = hs.element.get_or_add_rPr()
        rf = rpr.find(qn("w:rFonts"))
        if rf is None:
            rf = rpr.makeelement(qn("w:rFonts"), {}); rpr.append(rf)
        for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
            rf.set(qn(attr), "Times New Roman")
    sec = doc.sections[0]
    sec.page_width = Cm(21.0)
    sec.page_height = Cm(29.7)
    sec.left_margin = Cm(1.9)
    sec.right_margin = Cm(1.7)
    sec.top_margin = Cm(1.7)
    sec.bottom_margin = Cm(1.6)


def set_cell_bg(cell, color="EEEEEE"):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = tcPr.makeelement(qn("w:shd"), {qn("w:val"): "clear", qn("w:color"): "auto", qn("w:fill"): color})
    tcPr.append(shd)


def add_table(doc, rows):
    parsed = []
    for i, row in enumerate(rows):
        cells = [c.strip() for c in row.strip().strip("|").split("|")]
        if i == 1 and set("".join(cells).replace(" ", "")) <= set("-:"):
            continue
        parsed.append(cells)
    if not parsed:
        return
    ncol = max(len(r) for r in parsed)
    t = doc.add_table(rows=len(parsed), cols=ncol)
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    fs = 8.0 if ncol >= 7 else 9.0
    for ri, row in enumerate(parsed):
        for ci in range(ncol):
            cell = t.cell(ri, ci)
            txt = row[ci] if ci < len(row) else ""
            p = cell.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.0
            add_inline(p, txt, size=fs, base_bold=(ri == 0))
            if ri == 0:
                set_cell_bg(cell)
    # пустой абзац после таблицы
    doc.add_paragraph()


def main():
    md = open(MD, encoding="utf-8").read()
    lines = md.splitlines()
    doc = Document()
    setup(doc)

    i = 0
    para_buf = []
    list_kind = None

    def flush_para():
        nonlocal para_buf
        if para_buf:
            text = " ".join(para_buf)
            p = doc.add_paragraph()
            if text.startswith("**Table ") or text.startswith("**Figure "):
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p.paragraph_format.space_before = Pt(2)
                p.paragraph_format.space_after = Pt(8)
                add_inline(p, text, size=9.5)
            elif text in ("Глеб Легостаев", "Декабрь 2026"):
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                add_inline(p, text, size=11)
            else:
                p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
                add_inline(p, text)
            para_buf = []

    while i < len(lines):
        raw = lines[i]
        s = raw.strip()
        if s.startswith("```"):
            flush_para()
            code = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i]); i += 1
            i += 1
            for c in code:
                p = doc.add_paragraph()
                r = p.add_run(c if c else " ")
                set_run_font(r, size=8.5, name="Consolas")
            continue
        m = re.match(r"^(#{1,4})\s+(.*)$", s)
        if m:
            flush_para()
            lvl = min(len(m.group(1)), 3)
            h = doc.add_heading(level=lvl)
            add_inline(h, m.group(2))
            if lvl == 1:
                h.alignment = WD_ALIGN_PARAGRAPH.CENTER
            i += 1
            continue
        if s.startswith("|") and "|" in s[1:]:
            flush_para()
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(lines[i]); i += 1
            add_table(doc, rows)
            continue
        m = re.match(r"^-\s+(.*)$", s)
        if m:
            flush_para()
            p = doc.add_paragraph(style="List Bullet")
            add_inline(p, m.group(1))
            i += 1
            continue
        m = re.match(r"^(\d+)\.\s+(.*)$", s)
        if m:
            flush_para()
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(0.5)
            p.paragraph_format.first_line_indent = Cm(-0.5)
            add_inline(p, m.group(1) + ". " + m.group(2))
            i += 1
            continue
        if s == "":
            flush_para()
            i += 1
            continue
        para_buf.append(s)
        i += 1
    flush_para()

    doc.save(DOCX)
    print("saved", DOCX)


if __name__ == "__main__":
    main()
