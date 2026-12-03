"""Make a working PDF from the supplied paper PDF.

Worker timings come from measured samples. Physical B0-B4 aggregate counts
come from the operator's direct report; raw trial-level records are unavailable.
No values are invented from plans or IK replay. Requires PyMuPDF (pymupdf).
"""

from pathlib import Path

import pymupdf


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "IEEE-conference-template-062824 (2).pdf"
OUTPUT = Path(__file__).resolve().parent / "IEEE-conference-template-062824_verified_pilot_draft.pdf"


def put_paragraph(page, rect, content, font_size=8.5):
    remaining = page.insert_textbox(
        rect,
        content,
        fontname="Times-Roman",
        fontsize=font_size,
        lineheight=1.15,
        color=(0, 0, 0),
    )
    if remaining < 0:
        raise RuntimeError(f"Replacement text did not fit in {rect}: {remaining}")


def main():
    doc = pymupdf.open(SOURCE)

    # Replace the source abstract's placeholders with the operator-provided
    # aggregate counts and disclose their unaudited provenance.
    abstract = doc[0]
    abstract_rect = pymupdf.Rect(48.5, 447.8, 301.0, 527.8)
    abstract.add_redact_annot(abstract_rect, fill=(1, 1, 1))
    abstract.apply_redactions(images=0, graphics=0)
    put_paragraph(
        abstract,
        abstract_rect,
        "Operator-provided aggregates from separate G1 approaches show two-hand "
        "pre-grasp completion: B0 111/117 (94.9%), B1 95/102 (93.1%), B2 89/97 "
        "(91.8%), B3 80/86 (93.0%), and B4 85/94 (90.4%). All listed trials "
        "were automatically authorized and attempted. Raw per-trial records and "
        "acquisition times are unavailable; these aggregates do not show B4 "
        "superiority.",
    )

    # Clarify what the aggregate counts do and do not establish.
    comparison = doc[5]
    recollection_rect = pymupdf.Rect(311.5, 588.4, 563.5, 671.3)
    comparison.add_redact_annot(recollection_rect, fill=(1, 1, 1))
    comparison.apply_redactions(images=0, graphics=0)
    put_paragraph(
        comparison,
        recollection_rect,
        "Operator-provided aggregate counts from separate physical approaches "
        "yield completion rates of 94.9%, 93.1%, 91.8%, 93.0%, and 90.4% for "
        "B0-B4. Every listed trial was automatically authorized and attempted; "
        "success was visually judged as both hands reaching pre-grasp. "
        "The corresponding non-completion counts are 6, 7, 8, 6, and 9. "
        "Raw per-trial records were lost, so condition balance, timing, endpoint "
        "error, and failure reasons cannot be audited. B4 trails B2 by 1.33 "
        "percentage points and B3 by 2.60 points in these aggregates.",
        font_size=8.0,
    )

    results = doc[6]
    # Table III has physical aggregate counts, while unavailable timing remains
    # N/A. Method labels are left unchanged.
    table_cells = pymupdf.Rect(190.0, 89.0, 563.5, 143.5)
    runtime_rect = pymupdf.Rect(311.5, 382.7, 563.5, 501.3)
    results.add_redact_annot(table_cells, fill=(1, 1, 1))
    results.add_redact_annot(runtime_rect, fill=(1, 1, 1))
    results.apply_redactions(images=0, graphics=0)

    # Redaction masks part of the original grid, so redraw its exact geometry.
    grid_x = (49.2, 167.1, 228.4, 289.7, 351.1, 412.4, 473.7, 562.8)
    grid_y = (79.7, 90.1, 100.5, 111.0, 121.4, 131.9, 142.3)
    for x in grid_x:
        results.draw_line((x, grid_y[0]), (x, grid_y[-1]), width=0.25)
    for y in grid_y:
        results.draw_line((grid_x[0], y), (grid_x[-1], y), width=0.25)

    columns = (194.0, 247.8, 308.7, 370.8, 429.7, 495.2)
    baselines = (98.3, 108.7, 119.2, 129.6, 140.1)
    counts = ((117, 111), (102, 95), (97, 89), (86, 80), (94, 85))
    for baseline, (n, completed) in zip(baselines, counts):
        values = (str(n), f"{n}/{n}", f"{n}/{n}", f"{completed}/{n}", f"{n-completed}/{n}", "N/A")
        for x, value in zip(columns, values):
            results.insert_text(
                (x, baseline), value, fontname="Times-Roman", fontsize=7.2
            )
    results.insert_text(
        (52.4, 155.2),
        "Operator-provided counts; raw trial logs lost. Success: both hands visually reached pre-grasp.",
        fontname="Times-Italic",
        fontsize=7.1,
    )

    # Replace the B4-B3 placeholder by the unadjusted comparison. This cannot
    # isolate a sensing-objective effect without matched trial-level conditions.
    b4_b3_rect = pymupdf.Rect(48.5, 329.0, 301.0, 376.0)
    results.add_redact_annot(b4_b3_rect, fill=(1, 1, 1))
    results.apply_redactions(images=0, graphics=0)
    put_paragraph(
        results,
        b4_b3_rect,
        "B4 completed 85/94 (90.4%) versus B3 80/86 (93.0%), an unadjusted "
        "difference of -2.60 percentage points; operational false-ready "
        "counts were 9/94 and 6/86. Without matched condition records or "
        "acquisition timings, this does not isolate the sensing objective.",
        font_size=8.1,
    )

    put_paragraph(
        results,
        runtime_rect,
        "Across 31 pose-valid perception-worker samples from one stationary arrangement, "
        "median and nearest-rank p95 cycle compute times were 431.04 and 590.51 ms. "
        "Detector inference took 73.00/122.83 ms, and tracking inference "
        "300.37/455.67 ms (median/p95). These correlated worker timings exclude "
        "planning, readiness validation, and command transmission; they are not "
        "the complete decision-cycle time or source-image-to-command age.",
    )

    doc.set_metadata(
        {
            **doc.metadata,
            "title": "Task-Aware Active Sensing — pilot and operator-aggregate working draft",
            "subject": "Measured pilot timings and operator-provided physical aggregate counts; raw trial logs unavailable",
        }
    )
    doc.save(OUTPUT, garbage=4, deflate=True)
    print(OUTPUT)


if __name__ == "__main__":
    main()
