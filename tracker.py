"""Appends rows to the CSV files in ./data/ (data/gems.csv).

(During the Christmas 2026 event this file also kept the wave and run records; that code is under the
git tag christmas-event-2026, and the records themselves are still in data/.)
"""
import os, csv, datetime


def _ts(t):
    return datetime.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M:%S")


WRITE = True       # the app turns this off for developer test copies


def _append(path, fields, row):
    if not WRITE:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    new = not os.path.exists(path)
    if not new:
        with open(path, newline="", encoding="utf-8") as f:
            header = next(csv.reader(f), [])
        if header != fields:                 # older file: rewrite it with the new columns
            rows = load(path)
            with open(path, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
                w.writeheader()
                w.writerows(rows)
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        if new:
            w.writeheader()
        w.writerow(row)


def load(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))
