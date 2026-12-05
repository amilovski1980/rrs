"""Formatage partagé des coordonnées client sur les documents."""
from __future__ import annotations

import re

_POSTAL_CODE = re.compile(r"\b(\d{4,5})\b")


def split_address_lines(address: str) -> list[str]:
    """Sépare une adresse en lignes lisibles (rue, code postal + ville).

    Exemple : « 4 RUE DU PALAIS - 78490 MONTFORT-L'AMAURY » devient
    ``["4 RUE DU PALAIS", "78490 MONTFORT-L'AMAURY"]``.
    """
    text = str(address or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return []

    if "\n" in text:
        parts = [part.strip(" \t-–—,;") for part in text.splitlines()]
    else:
        match = _POSTAL_CODE.search(text)
        if match and match.start() > 0:
            street = text[: match.start()].strip(" \t-–—,;")
            city = text[match.start() :].strip()
            parts = [part for part in (street, city) if part]
        else:
            parts = [
                part.strip()
                for part in re.split(r"\s*[,;]\s*", text)
                if part.strip()
            ]

    cleaned = [re.sub(r"\s+", " ", part).strip() for part in parts if part.strip()]
    return cleaned or [re.sub(r"\s+", " ", text)]
