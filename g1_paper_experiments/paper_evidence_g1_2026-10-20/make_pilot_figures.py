#!/usr/bin/env python3
"""Generate descriptive pilot figures; these are not inferential statistics."""

import csv
import json
import re
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = ROOT / "experiment_data_g1_2026-09-25"
FIGURES = HERE / "figures"
FIGURES.mkdir(exist_ok=True)

COLORS = {
    "pilot_static_001": "#1f77b4",
    "pilot_static_002": "#d62728",
    "pilot_static_003": "#2ca02c",
    "pilot_static_004": "#9467bd",
    "pilot_static_005": "#ff7f0e",
}


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def static_summary():
    rows = read_csv(HERE / "PILOT_STATIC_RESULTS.csv")
    labels = [row["trial_id"].replace("pilot_static_", "S") for row in rows]
    translation = [float(row["translation_mean_mm"]) for row in rows]
    translation_p95 = [float(row["translation_p95_mm"]) for row in rows]
    rotation = [float(row["rotation_mean_deg"]) for row in rows]
    rotation_p95 = [float(row["rotation_p95_deg"]) for row in rows]
    colors = [COLORS[row["trial_id"]] for row in rows]
    x = np.arange(len(rows))

    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.2))
    for axis, mean, p95, ylabel in (
        (axes[0], translation, translation_p95, "Translation disagreement (mm)"),
        (axes[1], rotation, rotation_p95, "Task-aware rotation disagreement (deg)"),
    ):
        bars = axis.bar(x, mean, color=colors, alpha=0.9)
        axis.scatter(x, p95, marker="_", s=500, linewidth=2.2, color="black", label="p95")
        axis.set_xticks(x, labels)
        axis.set_ylabel(ylabel)
        axis.grid(axis="y", alpha=0.25)
        axis.legend(frameon=False)
        for bar, value in zip(bars, mean):
            axis.text(bar.get_x() + bar.get_width()/2, value, f"{value:.1f}",
                      ha="center", va="bottom", fontsize=8)
    fig.suptitle("RealSense-only pose pilot (descriptive; one trial per condition)")
    fig.tight_layout()
    fig.savefig(FIGURES / "static_trial_summary.png", dpi=220, bbox_inches="tight")
    plt.close(fig)


def error_vs_iou():
    fig, axis = plt.subplots(figsize=(7.2, 4.8))
    for index in range(1, 6):
        trial = f"pilot_static_{index:03d}"
        path = HERE / "source_time_reanalysis" / f"{trial}_2026-09-25" / "source_time_pairs.csv"
        rows = read_csv(path)
        x = [float(row["yolo_cad_iou"]) for row in rows if row["yolo_cad_iou"]]
        y = [float(row["translation_error_mm"]) for row in rows if row["yolo_cad_iou"]]
        axis.scatter(x, y, s=17, alpha=0.62, color=COLORS[trial],
                     label=trial.replace("pilot_static_", "S"))
    axis.set_xlabel("YOLO/CAD IoU")
    axis.set_ylabel("Translation disagreement (mm)")
    axis.set_title("IoU alone is not a monotonic pose-error proxy")
    axis.grid(alpha=0.25)
    axis.legend(ncol=5, frameon=False, fontsize=8)
    axis.text(0.01, 0.01, "Frame-level, temporally correlated pilot samples",
              transform=axis.transAxes, fontsize=8, color="#555555")
    fig.tight_layout()
    fig.savefig(FIGURES / "error_vs_iou.png", dpi=220, bbox_inches="tight")
    plt.close(fig)


def recovery_timeline():
    recovery = DATA / "pilot_recovery_001_2026-09-25"
    rows = read_csv(HERE / "source_time_reanalysis" / recovery.name / "source_time_pairs.csv")
    metadata = (recovery / "metadata.yaml").read_text(encoding="utf-8")
    match = re.search(r"starting_time:\s*\n\s*nanoseconds_since_epoch:\s*(\d+)", metadata)
    if not match:
        raise RuntimeError("could not parse rosbag starting_time")
    bag_start = int(match.group(1)) * 1e-9
    summary = json.loads((recovery / "phase_summary.json").read_text(encoding="utf-8"))
    time_s = np.asarray([int(row["fp_source_timestamp_ns"]) * 1e-9 - bag_start for row in rows])
    translation = np.asarray([float(row["translation_error_mm"]) for row in rows])
    rotation = np.asarray([float(row["rotation_error_raw_deg"]) for row in rows])
    strong = summary["phase_markers"]["strong_occlusion"]["first_time_from_bag_start_s"]
    recovery_start = summary["phase_markers"]["recovery_unoccluded"]["first_time_from_bag_start_s"]

    fig, axis = plt.subplots(figsize=(9.4, 4.6))
    second = axis.twinx()
    axis.scatter(time_s, translation, s=18, color="#1f77b4", alpha=0.75,
                 label="translation")
    second.scatter(time_s, rotation, s=18, color="#d62728", alpha=0.65,
                   label="rotation")
    axis.axvspan(strong, recovery_start, color="#f2c94c", alpha=0.22,
                 label="strong occlusion")
    axis.axvline(recovery_start, color="black", linestyle="--", linewidth=1,
                 label="occluder removed")
    axis.set_xlabel("Time from bag start (s)")
    axis.set_ylabel("Translation disagreement (mm)", color="#1f77b4")
    second.set_ylabel("Task-aware raw rotation disagreement (deg)", color="#d62728")
    axis.set_title("False reacquisition after strong occlusion (source-time pairs)")
    axis.grid(alpha=0.22)
    handles1, labels1 = axis.get_legend_handles_labels()
    handles2, labels2 = second.get_legend_handles_labels()
    axis.legend(handles1 + handles2, labels1 + labels2, frameon=False, loc="upper left")
    fig.tight_layout()
    fig.savefig(FIGURES / "recovery_timeline.png", dpi=220, bbox_inches="tight")
    plt.close(fig)


if __name__ == "__main__":
    static_summary()
    error_vs_iou()
    recovery_timeline()
    print(FIGURES)
