"""Petits utilitaires CSV partagés : export Excel-friendly et import tolérant."""
from __future__ import annotations

import csv
import io
import unicodedata
from datetime import date
from decimal import Decimal, InvalidOperation

from django.http import HttpResponse


def normalize_header(value: str) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(char for char in text if not unicodedata.combining(char))
    return " ".join(text.lower().replace("_", " ").split())


def csv_response(filename: str, header: list[str], rows: list[list]) -> HttpResponse:
    """CSV UTF-8 avec BOM et point-virgule : s'ouvre proprement dans Excel FR."""
    buffer = io.StringIO()
    buffer.write("\ufeff")
    writer = csv.writer(buffer, delimiter=";", quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
    writer.writerow(header)
    for row in rows:
        writer.writerow(["" if value is None else value for value in row])
    response = HttpResponse(buffer.getvalue(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}-{date.today():%Y%m%d}.csv"'
    return response


def read_csv(upload) -> tuple[list[str], list[dict[str, str]]]:
    """Lit un CSV (UTF-8, CP1252, point-virgule ou virgule) et renvoie les lignes normalisées."""
    raw = upload.read()
    if not raw:
        raise ValueError("Le fichier est vide.")
    text = None
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise ValueError("Encodage du fichier non reconnu.")

    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        class ExcelFr(csv.excel):
            delimiter = ";"

        dialect = ExcelFr

    reader = csv.reader(io.StringIO(text), dialect)
    raw_rows = [row for row in reader if any(str(cell).strip() for cell in row)]
    if len(raw_rows) < 2:
        raise ValueError("Le fichier doit contenir une ligne d'en-tête et au moins une ligne.")

    header = [normalize_header(cell) for cell in raw_rows[0]]
    rows: list[dict[str, str]] = []
    for raw_row in raw_rows[1:]:
        row = {}
        for index, key in enumerate(header):
            if not key:
                continue
            row[key] = str(raw_row[index]).strip() if index < len(raw_row) else ""
        if any(row.values()):
            rows.append(row)
    return header, rows


def pick(row: dict[str, str], *aliases: str) -> str:
    """Première valeur non vide parmi plusieurs en-têtes acceptés."""
    for alias in aliases:
        value = row.get(normalize_header(alias), "")
        if value:
            return value.strip()
    return ""


def digits(value: str, length: int) -> str:
    cleaned = "".join(char for char in str(value or "") if char.isdigit())
    return cleaned[:length]


def parse_decimal(value: str, default: Decimal | None = None) -> Decimal | None:
    text = str(value or "").strip().replace("\u202f", "").replace("\xa0", "")
    text = text.replace(" ", "").replace("€", "").replace("%", "")
    if not text:
        return default
    if "," in text and "." in text:
        text = text.replace(".", "").replace(",", ".")
    else:
        text = text.replace(",", ".")
    try:
        return Decimal(text).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return default


def parse_bool(value: str, default: bool = True) -> bool:
    text = normalize_header(value)
    if not text:
        return default
    return text in {"1", "oui", "yes", "true", "actif", "active", "vrai"}
