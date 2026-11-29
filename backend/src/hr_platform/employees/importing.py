import csv
import re
from datetime import date, datetime
from io import BytesIO, StringIO
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook

HEADERS = {
    "full_name": ("ФИО", "Имя", "Full name", "Name"),
    "email": ("Email", "E-mail", "Почта", "Электронная почта"),
    "department": ("Отдел", "Подразделение", "Department"),
    "position": ("Должность", "Position"),
    "hire_date": ("Дата выхода", "Дата приема", "Hire date", "Start date"),
    "status": ("Статус", "Status"),
}
STATUS = {
    "работает": "active",
    "активен": "active",
    "увольняется": "offboarding",
    "уволен": "inactive",
    "неактивен": "inactive",
    **{v: v for v in ("active", "offboarding", "inactive")},
}
EMAIL = re.compile(r"[^\s@<>;,]+@[^\s@<>;,]+\.[^\s@<>;,]+")
LIMIT = 2_000_000


def workbook(rows=()):
    book = Workbook()
    sheet = book.active
    sheet.append([v[0] for v in HEADERS.values()])
    for row in rows:
        sheet.append([row.get(k) for k in HEADERS])
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def read_file(raw, extension):
    if extension == "csv":
        try:
            source = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            source = raw.decode("cp1251")
        dialect = csv.Sniffer().sniff(source.splitlines()[0], delimiters=",;\t")
        yield from csv.reader(StringIO(source), dialect)
    elif extension == "xlsx":
        with ZipFile(BytesIO(raw)) as archive:
            if len(archive.infolist()) > 300 or sum(f.file_size for f in archive.infolist()) > 12_000_000:
                raise ValueError("fileLarge")
        book = load_workbook(BytesIO(raw), read_only=True, keep_links=False)
        try:
            sheet = book.active
            if (sheet.max_row or 0) > 5001 or (sheet.max_column or 0) > 128:
                raise ValueError("fileLarge")
            sheet.reset_dimensions()
            yield from sheet.iter_rows(max_col=128, values_only=True)
        finally:
            book.close()
    else:
        raise ValueError("fileType")


def parse_file(raw, extension):
    aliases = {label.casefold(): key for key, labels in HEADERS.items() for label in (*labels, key)}
    source = read_file(raw, extension)
    header = [aliases.get(str(v).strip().casefold()) for v in next(source, ())]
    mapped = [v for v in header if v]
    if set(HEADERS) - {"position"} - set(mapped) or len(mapped) != len(set(mapped)):
        raise ValueError("fileHeaders")
    rows, errors, seen = [], [], set()
    for number, values in enumerate(source, 2):
        if number > 5001:
            raise ValueError("fileLarge")
        if not any(value is not None and str(value).strip() for value in values):
            continue
        row = {key: str(value or "").strip() for key, value in zip(header, values) if key}
        row["email"] = row.get("email", "").lower()
        row["status"] = STATUS.get(row.get("status", "").casefold().replace("ё", "е"))
        row["position"] = row.get("position") or None
        invalid = []
        for key, limit in (("full_name", 160), ("email", 254), ("department", 120), ("position", 120)):
            value = row.get(key) or ""
            if len(value) > limit or (not value and key != "position"):
                invalid.append(key)
        if not EMAIL.fullmatch(row["email"]) or row["email"] in seen:
            invalid.append("email")
        seen.add(row["email"])
        if not row["status"]:
            invalid.append("status")
        for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%Y-%m-%d %H:%M:%S"):
            try:
                row["hire_date"] = datetime.strptime(row.get("hire_date", ""), fmt).date()
                break
            except ValueError:
                pass
        if not isinstance(row.get("hire_date"), date):
            invalid.append("hire_date")
        if invalid:
            errors.append({"row": number, "fields": sorted(set(invalid))})
        else:
            rows.append(row)
    return rows, errors
