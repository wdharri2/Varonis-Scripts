"""Extract and normalize unique hostnames from CSV input."""

import argparse
import csv
from pathlib import Path
from urllib.parse import urlsplit


def normalize(value):
    value = value.strip()
    if not value:
        return ""
    if "://" not in value and not value.startswith("//"):
        value = "//" + value
    return (urlsplit(value).hostname or "").lower().rstrip(".")


def extract(path, *, column=1, header=False, last_label=False):
    if column < 1:
        raise ValueError("Column must be positive.")
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        rows = csv.reader(handle)
        if header:
            next(rows, None)
        hosts = {normalize(row[column - 1]) for row in rows if len(row) >= column}
    if last_label:
        hosts = {host.rsplit(".", 1)[-1] for host in hosts}
    return sorted(hosts - {""})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--column", type=int, default=1)
    parser.add_argument("--header", action="store_true")
    parser.add_argument("--last-label", action="store_true")
    args = parser.parse_args()
    for host in extract(
        args.file, column=args.column, header=args.header, last_label=args.last_label
    ):
        print(host)


if __name__ == "__main__":
    main()
