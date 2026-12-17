"""Read the compact, unquoted numeric Retrosheet extracts by season."""
from __future__ import annotations

import gzip
from functools import lru_cache
from pathlib import Path


DIRECTORY = Path(__file__).resolve().parents[1] / "data" / "retrosheet"
ATTRIBUTION = ('The information used here was obtained free of charge from and is '
               'copyrighted by Retrosheet. Interested parties may contact '
               'Retrosheet at "www.retrosheet.org".')


@lru_cache(maxsize=4)
def rows_by_year(path: Path) -> dict[int, list[bytes]]:
    """Store rows as bytes so unused seasons need no Python objects per field."""
    years = {}
    if path.is_file():
        with gzip.open(path, "rb") as stream:
            next(stream)
            for row in stream:
                year = int(row.split(b",", 2)[1])
                years.setdefault(year, []).append(row)
    return years
