"""Convert data/processed/courses.json into data/processed/courses.csv."""

import csv
import json
from pathlib import Path

PROCESSED_DIR = Path(__file__).resolve().parent.parent / "processed"
JSON_PATH = PROCESSED_DIR / "courses.json"
CSV_PATH = PROCESSED_DIR / "courses.csv"

# CSV column name -> key in courses.json
COLUMNS = {
    "code": "code",
    "title": "title",
    "description": "desc",
    "units": "units",
    "level": "level",
    "letters": "letters",
    "sequence": "sequence",
    "prereq": "prereq",
    "antireq": "antireq",
}


def main() -> None:
    with JSON_PATH.open("r", encoding="utf-8") as handle:
        courses = json.load(handle)

    with CSV_PATH.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(COLUMNS), quoting=csv.QUOTE_ALL)
        writer.writeheader()
        for course in courses:
            writer.writerow({column: course.get(key) or "" for column, key in COLUMNS.items()})

    print(f"Wrote {len(courses)} courses to {CSV_PATH}")


if __name__ == "__main__":
    main()
