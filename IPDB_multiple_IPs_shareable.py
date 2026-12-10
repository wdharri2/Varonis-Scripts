"""Query public IP reputation providers using environment-based credentials."""

import argparse
import ipaddress
import json
import os
from urllib.parse import urlencode

from api_transport import ApiError, request_json


def lookup(address, *, timeout=20):
    parsed = ipaddress.ip_address(address)
    if getattr(parsed, "scope_id", None) is not None:
        raise ValueError("IPv6 scope identifiers are unsupported.")
    address = str(parsed)
    result = {"ip": address}
    providers = []
    if key := os.environ.get("ABUSEIPDB_API_KEY"):
        query = urlencode({"ipAddress": address, "maxAgeInDays": 90})
        providers.append((
            "abuseipdb", "https://api.abuseipdb.com/api/v2/check?" + query,
            {"Key": key, "Accept": "application/json"},
        ))
    if key := os.environ.get("VIRUSTOTAL_API_KEY"):
        providers.append((
            "virustotal", "https://www.virustotal.com/api/v3/ip_addresses/" + address,
            {"x-apikey": key, "Accept": "application/json"},
        ))
    if not providers:
        raise ValueError("Configure at least one IP reputation API key.")

    for name, url, headers in providers:
        try:
            result[name] = request_json(url, headers, timeout=timeout)
        except ApiError as error:
            result[name] = {"error": str(error)}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("addresses", nargs="+")
    parser.add_argument("--timeout", type=float, default=20)
    args = parser.parse_args()
    addresses = " ".join(args.addresses).replace(",", " ").split()
    if not addresses:
        parser.error("provide at least one IP address")
    failed = False
    for address in addresses:
        try:
            result = lookup(address, timeout=args.timeout)
        except ValueError as error:
            result = {"error": str(error)}
        print(json.dumps(result))
        failed |= "error" in result or any(
            isinstance(value, dict) and "error" in value for value in result.values()
        )
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
