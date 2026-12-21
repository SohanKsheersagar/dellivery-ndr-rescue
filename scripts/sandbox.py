"""HTTP helper for synthetic TMS sandbox checks."""
import secrets
import time

import httpx

BASE = "https://d2fx6o52qv8n2b.cloudfront.net/v1/"


def sandbox(path, data=None, key=None):
    headers = {}
    if key:
        headers["Authorization"] = "Bearer " + key
    if data is not None:
        headers["Idempotency-Key"] = secrets.token_hex(16)
    for attempt in range(4):
        response = httpx.request("GET" if data is None else "POST", BASE + path,
                                 json=data, headers=headers, timeout=20)
        if response.status_code < 500 and response.status_code != 429:
            break
        time.sleep(max(2**attempt, int(response.headers.get("Retry-After", 0))))
    return response.raise_for_status().json()
