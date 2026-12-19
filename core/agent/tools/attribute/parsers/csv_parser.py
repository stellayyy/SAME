"""CSV parser contract for normalized attribute records."""

import csv
import io


def read_csv_records(raw: bytes | str) -> list[dict]:
    text = raw.decode("utf-8-sig") if isinstance(raw, bytes) else raw
    return list(csv.DictReader(io.StringIO(text, newline="")))
