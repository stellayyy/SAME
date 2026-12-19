"""Format parsers used by attribute adapters."""

from .csv_parser import read_csv_records
from .json_parser import read_json_records, read_json_url

__all__ = ["read_csv_records", "read_json_records", "read_json_url"]
