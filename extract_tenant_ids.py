"""Extract unique identifiers from CSV input and batch the results."""

import argparse
import csv
import sys
from pathlib import Path


def extract(path, column="tenant_id"):
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.reader(handle, strict=True)
        headers = next(reader, ())
        positions = [
            index for index, name in enumerate(headers)
            if name.strip().casefold() == column.strip().casefold()
        ]
        if not positions:
            raise ValueError(f"Missing column: {column}")
        result = {}
        for row in reader:
            for index in positions:
                if index < len(row) and (value := row[index].strip()):
                    result[value] = None
    return list(result)


def batches(values, size=15):
    if size < 1:
        raise ValueError("Batch size must be positive.")
    return [values[i:i + size] for i in range(0, len(values), size)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--column", default="tenant_id")
    parser.add_argument("--batch-size", type=int, default=15)
    parser.add_argument("--delete-input", action="store_true")
    args = parser.parse_args()
    try:
        writer = csv.writer(sys.stdout, lineterminator="\n")
        groups = batches(extract(args.file, args.column), args.batch_size)
        for index, group in enumerate(groups):
            if index:
                writer.writerow([])
            writer.writerow(group)
        sys.stdout.flush()
        if args.delete_input:
            args.file.unlink()
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
