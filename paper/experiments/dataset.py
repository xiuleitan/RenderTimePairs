"""Dataset size, job-time distributions and shared-frame comparisons (Table 1)."""

import math
from statistics import fmean, median

from src.data import ROOT, load_pairs, rows, verify_inputs

from . import common as c
from .figures import BLUE, INK, PLUM, Figure, scale

PROJECTS = ("Charge", "Singularity")


def distribution(out, runs, means):
    f = Figure(out / "figure1.svg", 176, "Single-GPU runtimes and mean frame times")
    f.title(1, 8, "(a)  Single-GPU job duration")
    f.title(186, 8, "(b)  Shared frame means")
    for i, (label, color, mark) in enumerate(
        (("Charge", BLUE, "circle"), ("Singularity", PLUM, "diamond"))
    ):
        f.dot(42 + 83 * i, 23, color, mark)
        f.text(48 + 83 * i, 23, label)
    f.text(188, 23, "Dashed line marks equal times", 7.7)
    times = [r["minutes"] for r in runs]
    xy = [v for r in means for v in (r["old_s"], r["new_s"])]

    def log_ticks(vals):
        return range(math.floor(math.log10(min(vals))), math.ceil(math.log10(max(vals))) + 1)

    ticks = log_ticks(times)
    levels = log_ticks(xy)
    x = scale(min(ticks), max(ticks), 29, 171)
    y = scale(0, 1, 142, 35)
    u = scale(min(levels), max(levels), 224, 357)
    v = scale(min(levels), max(levels), 142, 35)
    for i in ticks:
        f.line(x(i), 35, x(i), 142)
        f.center(x(i), 151, f"{10**i:g}", 7.4)
    for p in (0, 0.25, 0.5, 0.75, 1):
        f.line(29, y(p), 171, y(p))
        f.text(26, y(p), f"{p:.0%}", 7.3, align="right")
    for i in levels:
        f.line(u(i), 35, u(i), 142)
        f.line(224, v(i), 357, v(i))
        f.center(u(i), 151, f"{10**i:g}", 7.3)
        f.text(220, v(i), f"{10**i:g}", 7.3, align="right")
    f.line(224, 142, 357, 35, INK, 0.75, (3, 2))
    for p, color, mark in (("Charge", BLUE, "circle"), ("Singularity", PLUM, "diamond")):
        values = sorted(r["minutes"] for r in runs if r["project"] == p)
        points = []
        for i, t in enumerate(values):
            points.extend(
                [
                    (x(math.log10(t)), y(i / len(values))),
                    (x(math.log10(t)), y((i + 1) / len(values))),
                ]
            )
        f.curve(points, color)
        f.dot(x(math.log10(median(values))), y(0.5), color, mark, 2.3)
        for r in means:
            if r["project"] == p:
                f.dot(
                    u(math.log10(r["old_s"])),
                    v(math.log10(r["new_s"])),
                    color,
                    mark,
                    1.6,
                    alpha=0.64,
                )
    f.center(100, 166, "Job wall time (min, log scale)")
    f.center(290, 166, "Earlier revision (s, log scale)")
    f.text(185, 88, "Later revision (s)", align="center", angle=90)
    f.save()


def run(out, quick=False, workers=1):
    verify_inputs()
    pairs = load_pairs()
    runs = []
    for r in rows(ROOT / "runs.csv"):
        pair = pairs[r["pair_id"]]
        runs.append(
            {
                "pair_id": pair.pair_id,
                "project": pair.project,
                "split": pair.split,
                "role": r["role"],
                "frames": int(r["frame_count"]),
                "minutes": float(r["job_wall_s"]) / 60,
            }
        )
    means = []
    for pair in pairs.values():
        overlap = pair.old_s.keys() & pair.new_s.keys()
        means.append(
            {
                "pair_id": pair.pair_id,
                "project": pair.project,
                "shared": len(overlap),
                "old_s": fmean(pair.old_s[f] for f in overlap),
                "new_s": fmean(pair.new_s[f] for f in overlap),
            }
        )
    stats = []
    for split in ("development", "test", "all"):
        for project in (*PROJECTS, "all"):
            r = [
                x for x in runs if split in ("all", x["split"]) and project in ("all", x["project"])
            ]
            stats.append(
                {
                    "split": split,
                    "project": project,
                    "pairs": len(r) // 2,
                    "frames": sum(x["frames"] for x in r),
                    "hours": math.fsum(x["minutes"] for x in r) / 60,
                }
            )
    c.check("table1", stats)
    c.write(out / "table1.csv", stats)
    c.write(out / "job_minutes.csv", runs)
    c.write(out / "shared_means.csv", means)
    distribution(out, runs, means)
    paired_frames(out, pairs)


def paired_frames(out, pairs):
    # Keep Fig. 2's original palette independent of the results figures.
    ink, sub, grid, axis = "#192F3D", "#425969", "#D4DFE3", "#8296A0"
    OLD, NEW, SHADE = "#286576", "#B0501B", "#E9EDEF"
    data = list(rows(ROOT / "frames.csv"))
    panels = [
        ("S-D12", (100, 165), [100, 120, 140, 160], [101, 135, 170, 208]),
        ("C-D24", (0, 400), [0, 100, 200, 300, 400], [101, 130, 165, 201]),
        ("S-D14", (65, 215), [80, 120, 160, 200], [101, 130, 160, 196]),
        ("D06", (34, 48), [36, 40, 44, 48], [101, 110, 120, 126, 132]),
    ]
    f = Figure(out / "figure2.svg", 201, "Frame rendering times for four revision pairs")
    f.line(38, 6, 56, 6, OLD, 1.35)
    f.text(60, 6, "Earlier revision", 8.4, color=ink)
    f.line(133, 6, 151, 6, NEW, 1.35, (4, 2))
    f.text(155, 6, "Later revision", 8.4, color=ink)
    f.rect(222, 2, 13, 8, "#BBCAD0")
    f.rect(222.5, 2.5, 12, 7, SHADE)
    f.text(239, 6, "Frames in one revision only", 8.4, color=ink)
    f.text(6, 100, "Frame rendering time (s)", 8.5, align="center", angle=90, color=ink)
    f.center(201, 195, "Frame number", 8.5, color=ink)
    for i, (case, limits, yticks, xticks) in enumerate(panels):
        records = [r for r in data if r["pair_id"] == case]
        left, top = 37 + (i % 2) * 176, 31 + (i // 2) * 85
        right, bottom = left + 151, top + 54
        ids = {
            role: {int(r["frame"]) for r in records if r["role"] == role} for role in ("old", "new")
        }
        frames = ids["old"] | ids["new"]
        pad = max(0.7, 0.016 * (max(frames) - min(frames)))
        x = scale(min(frames) - pad, max(frames) + pad, left, right)
        y = scale(*limits, bottom, top)
        f.title(left, top - 8, f"({'abcd'[i]})  {pairs[case].project}", color=ink)
        unmatched = ids["old"] ^ ids["new"]
        if unmatched:
            assert case == "D06" and unmatched == set(range(127, 133))
            f.rect(x(126.5), top, x(132.5) - x(126.5), bottom - top, SHADE)
        for v in yticks:
            f.line(left, y(v), right, y(v), grid)
            f.line(left - 2, y(v), left, y(v), axis)
            f.text(left - 4, y(v), v, 7.8, align="right", color=sub)
        for v in xticks:
            f.line(x(v), bottom, x(v), bottom + 2, axis)
            f.center(x(v), bottom + 8, v, 7.8, color=sub)
        f.line(left, top, left, bottom, sub, 0.6)
        f.line(left, bottom, right, bottom, sub, 0.6)
        for role, color, dash in [("old", OLD, ()), ("new", NEW, (4, 2))]:
            times = sorted(
                (int(r["frame"]), float(r["render_call_s"]))
                for r in records
                if r["role"] == role and r["first_frame_in_process"] == "False"
            )
            assert [v for v, t in times] == list(range(min(ids[role]) + 1, max(ids[role]) + 1))
            assert all(limits[0] <= t <= limits[1] for v, t in times)
            f.curve([(x(v), y(t)) for v, t in times], color, 0.97, dash)
    f.save()
