"""Summarize the bundled synthetic measurements by independent preparation."""

import csv
from collections import defaultdict
from pathlib import Path
from statistics import mean


def main():
    groups = defaultdict(list)
    with Path(__file__).with_name("measurement.csv").open(newline="", encoding="utf-8") as source:
        for row in csv.DictReader(source):
            key = row["preparation"], int(row["lag_ms"])
            groups[key].append(float(row["correlation"]) if row["correlation"] else None)

    print("preparation lag_ms observed missing mean")
    for (preparation, lag), responses in sorted(groups.items()):
        observed = [value for value in responses if value is not None]
        average = f"{mean(observed):.2f}" if observed else "NA"
        print(preparation, lag, len(observed), len(responses) - len(observed), average)


if __name__ == "__main__":
    main()
