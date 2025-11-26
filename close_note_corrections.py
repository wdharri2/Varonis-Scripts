"""Normalize investigation note text supplied through standard input."""

import re
import sys


def normalize(text):
    text = text.translate(str.maketrans({"“": "'", "”": "'", '"': "'"}))
    text = re.sub(r"(?<=\d) (?=\d)", "", text)
    return re.sub(r"\bbehaviour\b", "behavior", text, flags=re.IGNORECASE)


if __name__ == "__main__":
    sys.stdout.write(normalize(sys.stdin.read()))
