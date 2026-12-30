"""Render the two edges of the observed delivery region from the paired CSV."""

import csv
from pathlib import Path

SOURCE = Path(__file__).parent / "evidence/v1"


def plot():
    with (SOURCE / "pairs.csv").open() as f:
        rows = [r for r in csv.DictReader(f) if r["suite"] == "held_out"]
    if len(rows) != 400 or any(r["invalid_reason"] for r in rows):
        raise ValueError("expected 400 verified pairs")
    parts = [
        """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 850 470" role="img" aria-labelledby="title desc">
<title id="title">The pickup shift trades left-side deliveries for right-side deliveries</title>
<desc id="desc">Two details of the held-out set. Each column is a sampled start. Solid dots are deliveries. Crosses are misses. Vertical stripes mark changed outcomes.</desc>
<rect width="850" height="470" fill="#f6f5ef"/>
<g font-family="sans-serif" font-size="20" fill="#191c1a">
<text x="22" y="33" font-weight="bold">Starting offset · 0.1 mm bins</text>
<circle cx="464" cy="26" r="6"/><text x="479" y="33">Delivered</text>
<path d="M606 21l10 10m-10 0l10-10" stroke="#191c1a" stroke-width="2"/><text x="625" y="33">Missed</text>
<rect x="725" y="17" width="15" height="17" fill="#ffbd95"/><text x="749" y="33">Changed</text>"""
    ]
    for n, (lo, label) in enumerate([(-9, "Left edge"), (8, "Right edge")]):
        group = [r for r in rows if lo <= float(r["offset_mm"]) < lo + 2]
        y = 86 + 201 * n
        count = sum(r["delivery"] in ("regressed", "fixed") for r in group)
        parts.append(
            f'<text x="22" y="{y}" font-weight="bold">{label} · {count} {"losses" if n == 0 else "gains"}</text>'
        )
        for i, arm in enumerate(("Baseline", "+1 mm")):
            parts.append(f'<text x="22" y="{y + 50 + 43 * i}">{arm}</text>')
        for j in range(5):
            tick = lo + j / 2
            x = 147 + j * 165
            parts.append(f'<path d="M{x} {y + 19}v92" stroke="#cdd0c7"/>')
            parts.append(f'<text x="{x}" y="{y + 139}" text-anchor="middle">{tick:+g}</text>')
        for j, r in enumerate(group):
            # Center the glyph in its stratum; the title preserves the actual offset.
            x = 147 + 33 * (j + 0.5)
            parts.append(
                f'<g transform="translate({x} {y + 43})"><title>{r["id"]}: {r["offset_mm"]} mm, {r["delivery"]}</title>'
            )
            if r["delivery"] in ("regressed", "fixed"):
                parts.append('<rect x="-8" y="-16" width="16" height="75" fill="#ffbd95"/>')
            for i, arm in enumerate(("baseline", "candidate")):
                if r[arm + "_delivery_s"]:
                    parts.append(f'<circle cy="{i * 43}" r="5"/>')
                else:
                    parts.append(
                        f'<path d="M-4 {i * 43 - 4}l8 8m-8 0l8-8" stroke="#535b56" stroke-width="2.5"/>'
                    )
            parts.append("</g>")
    return "\n".join([*parts, "</g></svg>", ""])


if __name__ == "__main__":
    print(plot(), end="")
