"""Draw editable SVG versions of the manuscript figures from fresh results."""

import math
from decimal import ROUND_HALF_UP, Decimal
from xml.etree import ElementTree as ET

from src.data import rows

WIDTH = 372 * 72 / 72.27
INK, GRID, AXIS = "#000000", "#DEDEDE", "#858585"
DARK_GRAY, LIGHT_GRAY = "#595959", "#ADADAD"
BLUE, PLUM = "#345E87", "#81476E"
TEAL, RUST = "#00735E", "#B0501B"


def fmt(value, places=2, signed=False):
    v = Decimal(str(value)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    return ("+" if signed and v > 0 else "") + str(v).replace("-", "−")


def scale(a, b, left, right):
    return lambda v: left + (float(v) - a) * (right - left) / (b - a)


class Figure:
    """Single-column manuscript geometry in points, scaled for screen display."""

    def __init__(self, path, height, title):
        self.path = path
        self.root = ET.Element(
            "svg",
            xmlns="http://www.w3.org/2000/svg",
            width=str(round(3 * (WIDTH + 6))),
            height=str(3 * (height + 6)),
            viewBox=f"-3 -3 {WIDTH + 6} {height + 6}",
            style="font-family:Arial, Liberation Sans, sans-serif;stroke-linejoin:round",
        )
        ET.SubElement(self.root, "title").text = title
        self.rect(-3, -3, WIDTH + 6, height + 6, "white")

    def save(self):
        ET.indent(self.root)
        ET.ElementTree(self.root).write(self.path, encoding="utf-8", xml_declaration=True)

    def text(self, x, y, s, size=8, *, bold=False, align="left", angle=0, color=INK):
        attrs = {
            "font-size": str(size),
            "font-weight": "bold" if bold else "normal",
            "text-anchor": {"center": "middle", "left": "start", "right": "end"}[align],
            "transform": f"translate({x},{y}) rotate({-angle})",
        }
        ET.SubElement(self.root, "text", attrs, fill=color, y=str(0.34 * size)).text = str(s)

    def center(self, x, y, s, size=8, *, bold=False, color=INK):
        self.text(x, y, s, size, bold=bold, align="center", color=color)

    def title(self, x, y, s, *, color=INK):
        self.text(x, y, s, 9.2, bold=True, color=color)

    def rect(self, x, y, w, h, color):
        ET.SubElement(
            self.root, "rect", x=str(x), y=str(y), width=str(w), height=str(h), fill=color
        )

    def line(self, x, y, u, v, color=GRID, width=0.5, dash=()):
        self.curve([(x, y), (u, v)], color, width, dash)

    def curve(self, points, color, width=1, dash=()):
        attrs = {"stroke-width": str(width), "stroke": color, "fill": "none"}
        if dash:
            attrs["stroke-dasharray"] = " ".join(map(str, dash))
        ET.SubElement(self.root, "polyline", attrs, points=" ".join(f"{x},{y}" for x, y in points))

    def dot(self, x, y, color, shape="circle", radius=2, filled=True, alpha=1, face=None):
        attrs = {
            "stroke": color,
            "stroke-width": ".72",
            "opacity": str(alpha),
            "fill": (face or color) if filled else "none",
        }
        r = radius
        if shape == "square":
            r *= 0.92
            ET.SubElement(
                self.root,
                "rect",
                attrs,
                x=str(x - r),
                y=str(y - r),
                width=str(2 * r),
                height=str(2 * r),
            )
        elif shape == "diamond":
            r *= 1.22
            ET.SubElement(
                self.root,
                "polygon",
                attrs,
                points=f"{x},{y - r} {x + r},{y} {x},{y + r} {x - r},{y}",
            )
        else:
            ET.SubElement(self.root, "circle", attrs, cx=str(x), cy=str(y), r=str(r))

    def interval(self, x, y, lo, mid, hi, color, shape="circle"):
        self.line(x(lo), y, x(hi), y, color, 1.15)
        for v in (lo, hi):
            self.line(x(v), y - 2.25, x(v), y + 2.25, color, 0.85)
        self.dot(x(mid), y, color, shape, 1.75)


def bridge(out):
    data = {(r["model"], r["scheduler"]): r for r in rows(out / "figure4.csv")}
    models = ["NM", "FR", "HK", "GR", "TL", "Simplified", "Full", "Oracle-V"]
    f = Figure(
        out / "figure4.svg", 157, "Prediction and delivery across 160 queue–roster combinations"
    )
    f.title(1, 6, "(a)  Dispatch accuracy at w = 2")
    f.title(204, 6, "(b)  Mean JCT reduction vs. H0")
    f.text(1, 28, "Predictor", 7.8, bold=True)
    unweighted_x, limited_x, capture_x = 280, 321.5, 355
    for x, label, unit, color, marker in [
        (76, "Block occupancy", "NMAE (%)", None, None),
        (135, "Work error", "NMAE (%)", None, None),
        (177, "Over", "budget (%)", None, None),
        (231, "JCT gain", "(%)", None, None),
        (unweighted_x, "Unweighted", "(%)", BLUE, "square"),
        (limited_x, "Limited", "(%)", TEAL, "circle"),
        (capture_x, "Capture", "(%)", None, None),
    ]:
        f.center(x, 18, label, 7.7, bold=True)
        # Keep the marker and unit centered together under the policy name.
        if marker:
            f.dot(x - 7, 27.5, color, marker, 2)
        f.center(x + 3.5 if marker else x, 27.5, unit, 7.7)
    start, step = 35, 13.5
    end = start + step * len(models)
    f.line(199, 15, 199, end, GRID, 0.7)
    f.line(0, start, WIDTH, start, AXIS)
    f.line(0, end, WIDTH, end)
    bar, gain = scale(0, 32, 44, 86), scale(-4, 8, 205, 257)
    for axis, ticks in [(bar, (0, 10, 20, 30)), (gain, (-4, 0, 4, 8))]:
        for v in ticks:
            f.line(axis(v), start, axis(v), end, GRID if v else AXIS, 0.55)
            f.center(axis(v), end + 8, fmt(v, 0), 7.8)
    for i, model in enumerate(models):
        a, b = data[model, "Unweighted"], data[model, "LP-Full"]
        y = start + step * (i + 0.5)
        f.text(1, y, model, bold=model == "Full")
        f.rect(bar(0), y - 2, bar(b["block_occ_nmae_pct"]) - bar(0), 4, DARK_GRAY)
        f.text(111, y, fmt(b["block_occ_nmae_pct"]), align="right")
        f.center(135, y, fmt(b["rem_work_nmae_pct"]))
        f.center(177, y, fmt(b["budget_violation_rate"]))
        v1, v2 = a["net_vs_h0_pct"], b["net_vs_h0_pct"]
        # Separate the markers slightly in y, so even the FR pair stays visible.
        f.line(gain(v1), y - 2.25, gain(v2), y + 2.25, AXIS, 0.9)
        f.dot(gain(v1), y - 2.25, BLUE, "square", 1.72)
        f.dot(gain(v2), y + 2.25, TEAL, "circle", 1.72)
        f.center(unweighted_x, y, fmt(v1, signed=True))
        f.center(limited_x, y, fmt(v2, signed=True))
        f.center(capture_x, y, fmt(b["oracle_capture_pct"], 1))
    f.save()


def individual(out):
    stats = list(rows(out / "table6a.csv"))
    jobs = [r for r in rows(out / "individual_runs.csv") if float(r["weight"]) == 2]
    assert len(stats) == 4 and len(jobs) == 70 and len({r["pair_id"] for r in jobs}) == 35
    f = Figure(out / "figure5.svg", 172, "Individual JCT reductions and initial work estimates")
    f.title(1, 6, "(a)  Delivery gains by weight")
    f.title(193, 6, "(b)  Initial estimate and net gain at w = 2")
    f.line(186, 3, 186, 164, GRID, 0.65)
    f.dot(4, 20, TEAL)
    f.text(10, 20, "vs. sharing only")
    f.dot(89, 20, BLUE, "square")
    f.text(95, 20, "vs. no history")
    for x, s in [(9, "w"), (64, "Median and IQR"), (131, "Median"), (165, "No later")]:
        f.center(x, 34, s, 7.8, bold=True)
    top, bottom = 41, 142
    gain = scale(-5, 65, 22, 107)
    for v in (0, 15, 30, 45, 60):
        f.line(gain(v), top, gain(v), bottom, GRID if v else AXIS)
        f.center(gain(v), bottom + 8, v, 7.8)
    step = (bottom - top) / len(stats)
    for i, r in enumerate(stats):
        y = top + step * (i + 0.5)
        if i:
            f.line(1, y - step / 2, 181, y - step / 2)
        f.center(9, y, f"{float(r['weight']):g}", 8.5)
        for key, dy, color, shape in [
            ("prio_gain", -5, TEAL, "circle"),
            ("net_gain", 5, BLUE, "square"),
        ]:
            lo, mid, hi = (r[key + "_pct_" + q] for q in ("p25", "median", "p75"))
            f.interval(gain, y + dy, lo, mid, hi, color, shape)
            f.center(131, y + dy, fmt(mid) + "%", 7.9)
            f.center(165, y + dy, f"{int(r[key + '_nonloss_n'])}/{len(jobs)}")
    f.center(90, 163, "JCT reduction (%)", 8.3)

    for x, s, col, mark, fill in [
        (196, "Charge", BLUE, "circle", True),
        (236, "Singularity", PLUM, "diamond", True),
        (287, "Low load", DARK_GRAY, "circle", False),
        (330, "High load", DARK_GRAY, "circle", True),
    ]:
        f.dot(x, 20, col, mark, 2, fill)
        f.text(x + 5, 20, s, 7.8)
    f.text(213, 34, "Net gain vs. no history (%)", 7.8, bold=True)
    log_x = scale(math.log2(0.18), math.log2(5.2), 212, 367)
    y = scale(-60, 85, bottom, top)
    for v in range(-60, 81, 20):
        f.line(212, y(v), 367, y(v), GRID if v else AXIS, 0.5 if v else 0.8)
        f.text(208, y(v), fmt(v, 0), 7.8, align="right")
    for v in (0.25, 0.5, 1, 2, 4):
        x = log_x(math.log2(v))
        if v in (1, 2):
            f.line(x, top, x, bottom, AXIS, 0.75, (3, 2))
        f.center(x, bottom + 8, v, 7.8)
    # Filled high-load marks fit inside low-load outlines at coincident points.
    # Retain measured coordinates (no jitter) so threshold membership is exact.
    for r in sorted(jobs, key=lambda r: r["load"]):
        color, shape = (BLUE, "circle") if r["project"] == "Charge" else (PLUM, "diamond")
        high = r["load"] == "high"
        f.dot(
            log_x(math.log2(float(r["r_prior"]))),
            y(r["net_gain_pct"]),
            color,
            shape,
            1.65 if high else 2.45,
            high,
            0.63,
        )
    f.center(288, 163, "Initial work ratio (log scale)", 8.3)
    f.save()


def ablation(out):
    pairs = {(r["baseline"], r["candidate"]): r for r in rows(out / "contrasts.csv")}
    results = {r["arm"]: r for r in rows(out / "ablation.csv")}
    contrasts = [
        ("A1", "A2", "Queue cap"),
        ("A2", "A3", "Budget alone"),
        ("A3", "A7", "Reservation"),
        ("A7", "A8", "Short first block"),
        ("A8", "A9", "GPU limit"),
        ("A6", "A9", "Budget in LP-Full"),
        ("B3", "B5", "Reserve with Pr"),
        ("B5", "B4", "Budget with Pr"),
    ]
    policies = [
        ("A2", "FP"),
        ("A9", "LP-Full"),
        ("B3", "FP+Pr"),
        ("B5", "Res+Pr"),
        ("B4", "Full+Pr"),
        ("B7-30", "Aging+Pr"),
        ("B7-60", "Aging+Pr"),
        ("B7-120", "Aging+Pr"),
    ]
    f = Figure(
        out / "figure6.svg", 198, "Paired changes in JCT gain and delivery of jobs without history"
    )
    f.title(1, 6, "(a)  Change in net JCT gain (pp)")
    f.title(187, 6, "(b)  Jobs without history (min)")
    f.line(181, 3, 181, 194, GRID, 0.65)
    f.text(1, 21, "Rule added", bold=True)
    f.center(105, 21, "Paired 95% CI", 7.8, bold=True)
    f.center(159, 21, "Change", 7.8, bold=True)
    f.text(187, 21, "Policy", bold=True)
    f.rect(230, 15, 9, 3, DARK_GRAY)
    f.text(242, 16.5, "Wait", 7.8)
    f.rect(230, 24, 9, 3, LIGHT_GRAY)
    f.text(242, 25.5, "Stall", 7.8)
    for x, statistic, s in [(295, "P95", "Wait"), (324, "Mean", "Stall"), (355, "Mean", "JCT")]:
        f.center(x, 16.5, statistic, 7.7)
        f.center(x, 25.5, s, 7.8, bold=True)
    start, step = 31, 19
    end = start + step * len(contrasts)
    change, time = scale(-1, 3, 73, 137), scale(0, 260, 230, 278)
    for axis, ticks in [(change, (-1, 0, 1, 2, 3)), (time, (0, 125, 250))]:
        for v in ticks:
            f.line(axis(v), start, axis(v), end, GRID if v else AXIS, 0.55 if v else 0.8)
            f.center(axis(v), end + 8, fmt(v, 0, axis is change), 7.8)
    for i, (baseline, candidate, label) in enumerate(contrasts):
        y = start + (i + 0.5) * step
        r = pairs[baseline, candidate]
        mid, lo, hi = [r["d_net_pp" + suffix] for suffix in ("", "_lo", "_hi")]
        color = TEAL if float(lo) > 0 else RUST if float(hi) < 0 else DARK_GRAY
        f.text(1, y - 4, label)
        f.text(1, y + 4, baseline + " → " + candidate, 7.5)
        f.interval(change, y, lo, mid, hi, color)
        f.text(173, y, fmt(mid, 3, signed=True), 8, align="right")
    for i, (arm, label) in enumerate(policies):
        y = start + (i + 0.5) * step
        r = results[arm]
        f.text(187, y - 4, label)
        f.text(187, y + 4, arm, 7.5)
        for key, dy, x, color in [
            ("nohist_p95_wait", -2.55, 307, DARK_GRAY),
            ("nohist_post_start_stall", 2.55, 336, LIGHT_GRAY),
        ]:
            f.rect(time(0), y + dy - 1.8, time(r[key]) - time(0), 3.6, color)
            f.text(x, y, fmt(r[key]), 7.9, align="right")
        f.text(367, y, fmt(r["nohist_mean_jct"]), 7.9, align="right")
    f.save()


def scalability(out):
    def measured(section):
        return {
            (int(r["m"]), r["arm"]): r for r in rows(out / "scaling.csv") if r["section"] == section
        }

    short, long = measured("a"), measured("b")
    f = Figure(out / "figure7.svg", 253, "First-dispatch tails and GPU scaling in mixed queues")
    f.title(1, 6, "(a)  First wait without history (min)")
    f.dot(62, 21, BLUE, radius=1.65)
    f.text(67, 21, "P95", 7.8)
    f.dot(90, 21, RUST, "square", 1.65)
    f.text(95, 21, "Max", 7.8)
    f.text(1, 21, "Policy", 7.8, bold=True)
    f.text(146, 21, "P95", 7.8, bold=True, align="right")
    f.text(181, 21, "Max", 7.8, bold=True, align="right")
    wait = scale(0, 1200, 63, 114)
    for v in (0, 600, 1200):
        f.line(wait(v), 31, wait(v), 107)
        f.center(wait(v), 118, v, 7.8)
    labels = [
        ("A2", "FP"),
        ("A9", "LP-Full"),
        ("B3", "FP+Pr"),
        ("B5", "Res+Pr"),
        ("B4", "Full+Pr"),
        ("B7-60", "Aging+Pr"),
    ]
    for i, (arm, name) in enumerate(labels):
        r = short[5, arm]
        p, m = r["nohist_p95_wait"], r["nohist_max_wait"]
        y = 36.5 + i * 13
        f.text(1, y, f"{name} ({arm})", 7.7)
        f.line(wait(p), y - 1.5, wait(m), y + 1.5, AXIS, 1.05)
        f.dot(wait(p), y - 1.5, BLUE, radius=1.65)
        f.dot(wait(m), y + 1.5, RUST, "square", 1.65)
        f.text(146, y, fmt(p), 7.8, align="right")
        f.text(181, y, fmt(m), 7.8, align="right")

    def graph(left, top, title, ticks, lines):
        f.title(left, top, title)
        if ticks[0] != 0:
            f.text(left + 175, top, f"Y-axis {ticks[0]}–{ticks[-1]}%", 7.8, align="right")
        # Preserve the 1:2 spacing between the 5–10 and 10–20 GPU ranges.
        x = scale(5, 20, left + 30, left + 159)
        y = scale(ticks[0], ticks[-1], top + 101, top + 26)
        for t in ticks:
            f.line(left + 15, y(t), left + 175, y(t))
            f.text(left + 11, y(t), t, 7.8, align="right")
        for m in (5, 10, 20):
            f.center(x(m), top + 114, f"{m} GPUs", 7.8)
        for arm, field, label, offset, col, mark, dash, shifts in lines:
            lx = left + offset
            # At 10 GPUs the trim and yield rates differ by only 0.27 pp.
            # Use an open square around the dot without displacing either point.
            rejected = field == "budget_yield_pct"
            radius, face = (2.65, "#FFFFFF") if rejected else (1.65, col)
            f.line(lx - 6, top + 14, lx + 6, top + 14, col, 1, dash)
            f.dot(lx, top + 14, col, mark, radius, face=face)
            f.text(lx + 9, top + 14, label, 7.8)
            values = [long[m, arm][field] for m in (5, 10, 20)]
            assert all(ticks[0] <= float(v) <= ticks[-1] for v in values)
            points = [(x(m), y(v)) for m, v in zip((5, 10, 20), values, strict=True)]
            f.curve(points, col, 1.1, dash)
            for (px, py), v, shift in zip(points, values, shifts, strict=True):
                f.dot(px, py, col, mark, radius, face=face)
                label = fmt(v)
                w = 4.2 * len(label)
                f.rect(px - w / 2 - 0.4, py + shift - 3.15, w + 0.8, 6.3, "#FFFFFF")
                f.center(px, py + shift, label, 7.8)

    graph(
        193,
        6,
        "(b)  Mean JCT gain vs. H0",
        [8, 10, 12, 14, 16],
        [
            ("B7-60", "net_vs_h0_pct", "Aging+Pr", 9, RUST, "diamond", (2, 2), (-7, -7, -7)),
            ("B4", "net_vs_h0_pct", "Full+Pr", 75, TEAL, "circle", (), (7, 7, 7)),
            ("A9", "net_vs_h0_pct", "LP-Full", 135, BLUE, "square", (4, 2), (7, 7, 7)),
        ],
    )
    graph(
        1,
        134,
        "(c)  Overruns per admitted overtake (%)",
        [0, 6, 12, 18, 24],
        [
            ("B5", "actual_over_pct", "Res+Pr (B5)", 24, RUST, "square", (4, 2), (-7, -7, -7)),
            ("B4", "actual_over_pct", "Full+Pr (B4)", 108, TEAL, "circle", (), (7, 7, 7)),
        ],
    )
    graph(
        193,
        134,
        "(d)  Budget decisions in Full+Pr (%)",
        [0, 5, 10, 15, 20],
        [
            ("B4", "budget_yield_pct", "Rejected", 30, RUST, "square", (4, 2), (8, 8, -8)),
            ("B4", "budget_trim_pct", "Shortened", 109, BLUE, "circle", (), (-7, -9, 7)),
        ],
    )
    f.save()
