"""Check the published opaque palette, ratios and counterexamples, offline."""
from pathlib import Path

BASES = ("#0b1119", "#111b27")
COLORS = {
    "Text": "#f2f6fc", "Muted": "#9cb0c5", "Green": "#66e1bd",
    "Loss": "#ff977f", "Focus": "#f7cb76", "Divider": "#2a394c",
}


def luminance(color):
    def linear(byte):
        c = byte / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = map(linear, bytes.fromhex(color[1:]))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a, b):
    low, high = sorted((luminance(a), luminance(b)))
    return (high + 0.05) / (low + 0.05)


def verify(report):
    table = [line for line in report.splitlines() if line.startswith("|")]
    expected = [f"| Role | Color | Background {BASES[0]} | Surface {BASES[1]} |",
                "| --- | --- | ---: | ---: |"]
    for role, color in COLORS.items():
        values = [ratio(color, base) for base in BASES]
        if role == "Divider":
            if max(values) >= 3:
                raise ValueError("Divider counterexample changed")
        elif min(values) < (3 if role == "Focus" else 4.5):
            raise ValueError(f"{role} fails contrast on a dark base")
        expected.append(f"| {role} | {color} | {values[0]:.3f} | {values[1]:.3f} |")
    if table != expected:
        raise ValueError("Published palette or ratios differ from the calculated table")
    for role, reference in (("Focus", "1.053"), ("Loss", "1.309")):
        value = ratio(COLORS[role], COLORS["Green"])
        if value >= 3 or f"{value:.3f}" != reference or reference not in report:
            raise ValueError(f"{role} against green counterexample changed")


if __name__ == "__main__":
    verify(Path(__file__).with_name("Contrast.md").read_text(encoding="utf-8"))
    print("PASS 8 text pairs, 2 focus pairs, 4 low-contrast counterexamples")
