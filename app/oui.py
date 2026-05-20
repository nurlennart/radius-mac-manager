import csv
import os
import re

_oui: dict[str, str] = {}

_CSV_PATH = os.path.join(os.path.dirname(__file__), "oui.csv")


def load_oui() -> None:
    with open(_CSV_PATH, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            key = row["Assignment"].strip().lower()
            _oui[key] = row["Organization Name"].strip()


def lookup(mac: str) -> str | None:
    clean = re.sub(r"[:\-.\s]", "", mac).lower()
    if len(clean) < 6:
        return None
    return _oui.get(clean[:6])
