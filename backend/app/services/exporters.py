from __future__ import annotations

import csv
import io
import json
import zipfile
from datetime import date, datetime
from typing import Any

from fastapi.responses import JSONResponse, Response
from openpyxl import Workbook
from openpyxl.cell.cell import TYPE_STRING

CLEAN_APP_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
    "<Application>Microsoft Excel</Application>"
    "</Properties>"
)


def _format_cell(val: Any) -> Any:
    if val is None:
        return ""
    if isinstance(val, datetime):
        return val.isoformat()
    if isinstance(val, date):
        return val.isoformat()
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, (list, dict)):
        return json.dumps(val, ensure_ascii=False, separators=(",", ":"))
    return val


def _flatten_rows(rows: list[dict[str, Any]], headers: list[str]) -> list[list[Any]]:
    table: list[list[Any]] = []
    for row in rows:
        flat: dict[str, Any] = {}
        for k, v in row.items():
            if k == "context" and isinstance(v, dict):
                for ck, cv in v.items():
                    flat[f"context.{ck}"] = cv
            else:
                flat[k] = v
        table.append([_format_cell(flat.get(h)) for h in headers])
    return table


def build_csv_bytes(rows: list[dict[str, Any]], headers: list[str]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=",", quotechar='"', quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
    writer.writerow(headers)
    for vals in _flatten_rows(rows, headers):
        writer.writerow(["" if v is None else str(v) for v in vals])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def build_xlsx_bytes(rows: list[dict[str, Any]], headers: list[str], sheet_title: str = "Report") -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_title[:31]

    wb.properties.creator = "JARIK Obeme"
    wb.properties.lastModifiedBy = ""
    wb.properties.description = None
    wb.properties.subject = None
    wb.properties.keywords = None
    wb.properties.category = None
    wb.properties.title = None

    ws.append(headers)
    for row_vals in _flatten_rows(rows, headers):
        row_idx = ws.max_row + 1
        for col_idx, val in enumerate(row_vals, start=1):
            cell = ws.cell(row=row_idx, column=col_idx)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                cell.value = val
            else:
                cell.value = "" if val is None else str(val)
                cell.data_type = TYPE_STRING
                cell.number_format = "@"

    raw_buf = io.BytesIO()
    wb.save(raw_buf)
    raw_buf.seek(0)

    clean_buf = io.BytesIO()
    with zipfile.ZipFile(raw_buf, "r") as zin, zipfile.ZipFile(clean_buf, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            if item.filename == "docProps/app.xml":
                zout.writestr(item, CLEAN_APP_XML.encode("utf-8"))
            else:
                zout.writestr(item, zin.read(item.filename))
    return clean_buf.getvalue()


def format_report_response(
    *,
    items_json: list[dict[str, Any]],
    headers: list[str],
    fmt: str,
    filename_stem: str,
    sheet_title: str,
) -> Response:
    if fmt == "json":
        return JSONResponse(content=items_json)
    if fmt == "csv":
        data = build_csv_bytes(items_json, headers)
        return Response(
            content=data,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{filename_stem}.csv"'},
        )
    data = build_xlsx_bytes(items_json, headers, sheet_title=sheet_title)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename_stem}.xlsx"'},
    )
