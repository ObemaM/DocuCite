# -*- coding: utf-8 -*-
"""Генератор синтетического корпуса (36 документов: 9 PDF, 9 DOCX, 9 MD, 9 TXT)."""

from pathlib import Path
import hashlib
import json
import zipfile
import pymupdf
from docx import Document

from specs_part1 import DEPTS, VERS, DOCS_PART1, RELATIONS_PART1
from specs_part2 import DOCS_PART2, RELATIONS_PART2
from specs_part3 import DOCS_PART3, RELATIONS_PART3

BASE_DIR = Path(__file__).resolve().parent
FILES_DIR = BASE_DIR / "files"
AUTHOR = "JARIK Obeme"
FONT_REG = r"C:\Windows\Fonts\lucon.ttf"
FONT_BOLD = r"C:\Windows\Fonts\lucon.ttf"

CLEAN_CORE_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
    'xmlns:dc="http://purl.org/dc/elements/1.1/" '
    'xmlns:dcterms="http://purl.org/dc/terms/" '
    'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
    f"<dc:creator>{AUTHOR}</dc:creator>"
    "<cp:lastModifiedBy></cp:lastModifiedBy>"
    "<dc:subject></dc:subject><dc:description></dc:description><cp:keywords></cp:keywords>"
    '<dcterms:created xsi:type="dcterms:W3CDTF">2027-01-01T10:00:00Z</dcterms:created>'
    '<dcterms:modified xsi:type="dcterms:W3CDTF">2027-01-01T10:00:00Z</dcterms:modified>'
    "</cp:coreProperties>"
)
CLEAN_APP_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
    "<Application>Microsoft Office Word</Application><AppVersion>16.0000</AppVersion></Properties>"
)


def header_meta(spec: dict) -> str:
    depts = sorted({d for d, _ in spec["scopes"]})
    vers = sorted({v for _, v in spec["scopes"]})
    period = f"{spec['valid_from']} — {spec['valid_to'] or 'бессрочно'}"
    return (
        f"Коллекция: {spec['collection']} | Код: {spec['source_code']} | Редакция: {spec['number']} | "
        f"Период: {period} | Подразделения: {', '.join(depts)} | Версии ПО: {', '.join(vers)}"
    )


def render_blocks(spec: dict) -> list[tuple]:
    blocks = [("h1", f"{spec['source_name']} (редакция {spec['number']})"), ("p", header_meta(spec))]
    for title, items in spec["sections"]:
        lvl = "h3" if title.split(" ")[0].count(".") >= 2 else "h2"
        blocks.append((lvl, title))
        table_rows = []
        for item in items:
            if isinstance(item, tuple):
                table_rows.append(item)
            else:
                if table_rows:
                    blocks.append(("table", table_rows))
                    table_rows = []
                blocks.append(("p", item))
        if table_rows:
            blocks.append(("table", table_rows))
    return blocks


def write_md(path: Path, spec: dict):
    out = []
    for kind, val in render_blocks(spec):
        if kind == "h1":
            out.append(f"# {val}\n")
        elif kind == "h2":
            out.append(f"## {val}\n")
        elif kind == "h3":
            out.append(f"### {val}\n")
        elif kind == "p":
            out.append(f"{val}\n")
        elif kind == "table":
            out.append("| " + " | ".join(val[0]) + " |")
            out.append("| " + " | ".join(["---"] * len(val[0])) + " |")
            for row in val[1:]:
                out.append("| " + " | ".join(row) + " |")
            out.append("")
    path.write_text("\n".join(out).strip() + "\n", encoding="utf-8")


def write_txt(path: Path, spec: dict):
    out = []
    for kind, val in render_blocks(spec):
        if kind in ("h1", "h2", "h3"):
            out.append(val.upper() if kind == "h1" else val)
            out.append(("=" if kind == "h1" else "-") * min(len(val), 72))
        elif kind == "p":
            out.append(val)
        elif kind == "table":
            for row in val:
                out.append(" | ".join(row))
        out.append("")
    path.write_text("\n".join(out).strip() + "\n", encoding="utf-8")


def write_docx(path: Path, spec: dict):
    doc = Document()
    for kind, val in render_blocks(spec):
        if kind == "h1":
            doc.add_heading(val, level=1)
        elif kind == "h2":
            doc.add_heading(val, level=2)
        elif kind == "h3":
            doc.add_heading(val, level=3)
        elif kind == "p":
            doc.add_paragraph(val)
        elif kind == "table":
            tbl = doc.add_table(rows=len(val), cols=len(val[0]))
            tbl.style = "Table Grid"
            for r_idx, row in enumerate(val):
                for c_idx, cell in enumerate(row):
                    tbl.cell(r_idx, c_idx).text = cell
    doc.save(path)
    tmp = path.with_suffix(".tmp.docx")
    with zipfile.ZipFile(path, "r") as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            if item.filename == "docProps/core.xml":
                zout.writestr(item, CLEAN_CORE_XML.encode("utf-8"))
            elif item.filename == "docProps/app.xml":
                zout.writestr(item, CLEAN_APP_XML.encode("utf-8"))
            else:
                zout.writestr(item, zin.read(item.filename))
    tmp.replace(path)


def write_pdf(path: Path, spec: dict):
    pdf = pymupdf.open()
    page = pdf.new_page(width=595, height=842)
    font = pymupdf.Font(fontfile=FONT_REG)
    y = 50.0
    for kind, val in render_blocks(spec):
        text = "\n".join(" | ".join(r) for r in val) if kind == "table" else val
        is_head = kind in ("h1", "h2", "h3")
        fsize = 12.5 if kind == "h1" else (10.5 if is_head else 9.2)
        line_h = fsize * 1.5
        lines = sum(max(1, (len(ln) // 64) + 1) for ln in text.split("\n"))
        box_h = max(24.0, (lines + 1) * line_h)
        if y + box_h > 790:
            page = pdf.new_page(width=595, height=842)
            y = 50.0
        while True:
            tw = pymupdf.TextWriter(page.rect)
            rect = pymupdf.Rect(48, y, 547, min(800, y + box_h))
            rem = tw.fill_textbox(rect, text, font=font, fontsize=fsize)
            if not rem:
                tw.write_text(page)
                y += box_h + 6
                break
            box_h += 40
            if y + box_h > 800:
                page = pdf.new_page(width=595, height=842)
                y = 50.0
    pdf.del_xml_metadata()
    pdf.set_metadata({"title": spec["source_name"], "author": AUTHOR, "subject": "", "keywords": "", "creator": "", "producer": ""})
    pdf.save(path, deflate=True, clean=True)
    pdf.close()


def main():
    FILES_DIR.mkdir(parents=True, exist_ok=True)
    docs = DOCS_PART1 + DOCS_PART2 + DOCS_PART3
    rels = RELATIONS_PART1 + RELATIONS_PART2 + RELATIONS_PART3
    writers = {"md": write_md, "txt": write_txt, "docx": write_docx, "pdf": write_pdf}
    manifest_docs = []
    for spec in docs:
        fname = f"{spec['rev_key']}.{spec['format']}"
        fpath = FILES_DIR / fname
        writers[spec["format"]](fpath, spec)
        sha = hashlib.sha256(fpath.read_bytes()).hexdigest()
        manifest_docs.append({
            **{k: spec[k] for k in ("rev_key", "collection", "source_code", "source_name", "number", "format", "valid_from", "valid_to", "status", "effective_at")},
            "filename": fname, "rel_path": f"files/{fname}", "sha256": sha,
            "scopes": [{"department": d, "software_version": v} for d, v in spec["scopes"]],
            "headings": [t for t, _ in spec["sections"]],
        })
    manifest = {
        "departments": DEPTS, "software_versions": VERS,
        "collections": ["Заявки", "Доступ", "Оборудование и резерв"],
        "document_count": len(manifest_docs),
        "documents": manifest_docs,
        "relations": [{"from_rev_key": f, "to_rev_key": t, "kind": k} for f, t, k in rels],
    }
    (BASE_DIR / "corpus_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Generated {len(manifest_docs)} documents and {len(rels)} relations.")


if __name__ == "__main__":
    main()
