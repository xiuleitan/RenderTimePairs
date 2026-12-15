"""Regenerate the two README plots with Python's standard library."""

from compare import ROOT, ROLES, load_pair

COLORS = {"old": "#15649a", "new": "#c2491b"}
PANELS = [
    ("D04", "Charge", [101, 114, 127, 140, 152], [0, 200, 400, 600], 700),
    ("S-D08", "Singularity", [101, 159, 217, 275, 333], [0, 20, 40, 60, 80], 80),
]


def panel(left, pair_id, project, xticks, yticks, ceiling):
    series = load_pair(pair_id)
    start, end = xticks[0], xticks[-1]

    def x(f):
        return 64 + 410 * (f - start) / (end - start)

    def y(seconds):
        if not 0 <= seconds <= ceiling:
            raise ValueError("Value outside plot limits")
        return 282 - 205 * seconds / ceiling

    yield f'<g transform="translate({left},0)">'
    yield f'<text x="22" y="34" font-size="22" font-weight="700">{project} · {pair_id}</text>'
    yield '<text x="22" y="59" fill="#526574">Wall time (seconds)</text>'
    for tick in yticks:
        v = y(tick)
        yield f'<path d="M64 {v}H474" stroke="#d7e1e6"/>'
        yield f'<text x="53" y="{v+5}" text-anchor="end">{tick}</text>'
    for tick in xticks:
        h = x(tick)
        yield f'<text x="{h}" y="306" text-anchor="middle">{tick}</text>'
    yield '<text x="269" y="332" text-anchor="middle">Frame number</text>'
    for j, role in enumerate(ROLES):
        run = series[role]
        if sorted(run) != list(range(start, end + 1)):
            raise ValueError(f"Unexpected frame numbers for {pair_id}")
        color = COLORS[role]
        dash = ' stroke-dasharray="7 4"' if role == "new" else ""
        key = 234 + j * 130
        label = role.title() + " r" + run[start]["revision"]
        yield f'<path d="M{key} 29h27" stroke="{color}" stroke-width="3"{dash}/>'
        yield f'<text x="{key+33}" y="34" fill="{color}" font-weight="700">{label}</text>'
        points = [(x(f), y(float(run[f]["frame_wall_s"]))) for f in sorted(run)]
        coords = " ".join(f"{a:.2f},{b:.2f}" for a, b in points)
        yield (f'<polyline fill="none" stroke="{color}" stroke-width="2.6" '
               f'stroke-linejoin="round"{dash} points="{coords}"/>')
        yield f'<circle cx="{points[0][0]}" cy="{points[0][1]}" r="4.2" fill="{color}"/>'
    yield '</g>'


def main():
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 352" width="1024" height="352" '
        'font-family="Arial, Helvetica, sans-serif" font-size="16" fill="#223848">',
        '<title>Measured frame wall times for two pairs of shot revisions</title>',
        '<desc>Old revisions use solid blue lines. New revisions use dashed orange lines. '
        'First frames are included. Each panel has its own scale.</desc>',
        '<rect width="1024" height="352" rx="12" fill="#f8fafc"/>',
        '<path d="M512 22v308" stroke="#d7e1e6"/>',
    ]
    for i, args in enumerate(PANELS):
        svg.extend(panel(512 * i, *args))
    svg.append("</svg>")
    (ROOT / "figures" / "traces.svg").write_text("\n".join(svg) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
