"""Small JSON parser contract for portal responses."""

import json
from decimal import Decimal
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def read_json_records(raw: bytes | str):
    text = raw.decode("utf-8-sig") if isinstance(raw, bytes) else raw
    return json.loads(text, parse_float=Decimal)


def read_json_url(url: str):
    request = Request(url, headers={
        "User-Agent": "SAME-Research-Prototype/1.0",
        "Accept": "application/json",
    })
    for attempt in range(3):
        try:
            with urlopen(request, timeout=18) as response:
                return json.load(response, parse_float=Decimal)
        except (URLError, TimeoutError, ConnectionError) as error:
            retryable_http = isinstance(error, HTTPError) and error.code in {408, 429, 500, 502, 503, 504}
            if attempt == 2 or (isinstance(error, HTTPError) and not retryable_http):
                raise
            sleep(0.5 * (attempt + 1))
