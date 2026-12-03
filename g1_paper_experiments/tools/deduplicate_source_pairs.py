#!/usr/bin/env python3
"""Audit and de-duplicate a stationary pose/reference pair CSV by source frame."""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

import numpy as np


def describe(rows, field):
    values = np.asarray([float(row[field]) for row in rows if row[field]], dtype=float)
    if not len(values):
        return None
    return {
        "n": int(len(values)),
        "mean": float(np.mean(values)),
        "median": float(np.median(values)),
        "p95": float(np.percentile(values, 95)),
        "min": float(np.min(values)),
        "max": float(np.max(values)),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pairs", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    with args.pairs.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        fields = reader.fieldnames
        rows = list(reader)
    if not fields or "fp_source_timestamp_ns" not in fields:
        parser.error("input must contain fp_source_timestamp_ns")
    by_source = {}
    for row in rows:
        source = row["fp_source_timestamp_ns"]
        if source not in by_source or int(row["fp_record_timestamp_ns"]) < int(
            by_source[source]["fp_record_timestamp_ns"]
        ):
            by_source[source] = row
    unique = sorted(by_source.values(), key=lambda row: int(row["fp_source_timestamp_ns"]))
    counts = Counter(row["fp_source_timestamp_ns"] for row in rows)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    with (args.output_dir / "source_time_pairs_unique.csv").open(
        "w", newline="", encoding="utf-8"
    ) as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(unique)
    summary = {
        "source_pairs_csv": str(args.pairs.resolve()),
        "selection": "one row per FP RGB source timestamp; earliest FP bag record retained",
        "input_pair_rows": len(rows),
        "unique_source_frames": len(unique),
        "duplicate_source_ids": {key: count for key, count in counts.items() if count > 1},
        "all_selected_exact_source_match": all(
            row["fp_source_timestamp_ns"] == row["reference_source_timestamp_ns"]
            for row in unique
        ),
        "translation_error_mm": describe(unique, "translation_error_mm"),
        "rotation_error_raw_deg": describe(unique, "rotation_error_raw_deg"),
        "rotation_error_box_symmetry_deg": describe(unique, "rotation_error_box_symmetry_deg"),
        "yolo_cad_iou": describe(unique, "yolo_cad_iou"),
        "fp_record_minus_source_ms": describe(unique, "fp_record_minus_source_ms"),
        "reference_record_minus_source_ms": describe(unique, "reference_record_minus_source_ms"),
        "limitation": "One stationary same-camera recording, not independent physical trials.",
    }
    with (args.output_dir / "source_time_unique_summary.json").open(
        "w", encoding="utf-8"
    ) as stream:
        json.dump(summary, stream, indent=2)
        stream.write("\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
