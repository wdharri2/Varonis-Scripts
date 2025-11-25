"""JSON HTTPS transport with verified TLS and credential-safe errors."""

import json
import math
import ssl
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPSHandler, HTTPRedirectHandler, Request, build_opener


class ApiError(RuntimeError):
    """An API request failed."""


class RejectRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request_json(url, headers, *, method="GET", body=None, timeout=20):
    if urlsplit(url).scheme != "https":
        raise ValueError("API requests require HTTPS.")
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("Timeout must be positive and finite.")
    opener = build_opener(
        HTTPSHandler(context=ssl.create_default_context()), RejectRedirects()
    )
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = Request(url, data=data, headers=headers, method=method)
    try:
        with opener.open(request, timeout=timeout) as response:
            result = json.load(response)
    except HTTPError as error:
        status = error.code
        error.close()
        raise ApiError(f"HTTP {status}") from None
    except (URLError, OSError):
        raise ApiError("Connection failed or timed out.") from None
    except (ValueError, UnicodeError):
        raise ApiError("Invalid JSON response.") from None
    if not isinstance(result, dict):
        raise ApiError("Expected a JSON object.")
    return result
