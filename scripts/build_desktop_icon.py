"""Generate a crisp 1024x1024 black-background white Tesla 'T' macOS app icon."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw


def cubic_bezier(p0, p1, p2, p3, steps: int = 40) -> list[tuple[float, float]]:
    pts = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = (mt**3) * p0[0] + 3 * (mt**2) * t * p1[0] + 3 * mt * (t**2) * p2[0] + (t**3) * p3[0]
        y = (mt**3) * p0[1] + 3 * (mt**2) * t * p1[1] + 3 * mt * (t**2) * p2[1] + (t**3) * p3[1]
        pts.append((x, y))
    return pts


def build_icon_png(out_path: Path) -> None:
    # 2x supersampling (2048 -> 1024) for razor-sharp anti-aliasing
    size = 2048
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # macOS-style squircle-like rounded black icon background with subtle padding
    pad = int(size * 0.08)
    radius = int(size * 0.20)
    draw.rounded_rectangle(
        [pad, pad, size - pad, size - pad],
        radius=radius,
        fill=(10, 10, 12, 255),
    )

    def s(x_norm: float, y_norm: float) -> tuple[float, float]:
        # Map normalized [-1, 1] x [-1, 1] into icon canvas
        cx, cy = size * 0.5, size * 0.51
        scale = size * 0.34
        return (cx + x_norm * scale, cy + y_norm * scale)

    white = (255, 255, 255, 255)

    # 1. Top detached curved Tesla brow arc
    top_outer = cubic_bezier(
        s(-0.92, -0.58), s(-0.35, -0.82), s(0.35, -0.82), s(0.92, -0.58), steps=60
    )
    top_inner = cubic_bezier(
        s(0.86, -0.50), s(0.32, -0.71), s(-0.32, -0.71), s(-0.86, -0.50), steps=60
    )
    draw.polygon(top_outer + top_inner, fill=white)

    # 2. Main Tesla 'T' body (curved crossbar with center V-notch + tapered vertical shield stem)
    # Left wing top arc -> center notch -> right wing top arc
    left_top = cubic_bezier(
        s(-0.82, -0.42), s(-0.46, -0.56), s(-0.22, -0.58), s(-0.13, -0.55), steps=40
    )
    notch = [s(-0.13, -0.55), s(0.0, -0.41), s(0.13, -0.55)]
    right_top = cubic_bezier(
        s(0.13, -0.55), s(0.22, -0.58), s(0.46, -0.56), s(0.82, -0.42), steps=40
    )

    # Right wing tip -> under-wing curve -> stem right edge -> bottom point
    right_under = cubic_bezier(
        s(0.82, -0.42), s(0.68, -0.28), s(0.35, -0.34), s(0.20, -0.34), steps=40
    )
    stem_right = [s(0.20, -0.34), s(0.13, -0.22), s(0.0, 0.92)]
    stem_left = [s(0.0, 0.92), s(-0.13, -0.22), s(-0.20, -0.34)]
    left_under = cubic_bezier(
        s(-0.20, -0.34), s(-0.35, -0.34), s(-0.68, -0.28), s(-0.82, -0.42), steps=40
    )

    t_poly = left_top + notch + right_top + right_under + stem_right + stem_left + left_under
    draw.polygon(t_poly, fill=white)

    final_img = img.resize((1024, 1024), Image.Resampling.LANCZOS)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    final_img.save(out_path, format="PNG")
    print(f"Saved icon PNG to {out_path}")


if __name__ == "__main__":
    build_icon_png(
        Path("/Users/mike/.gemini/antigravity/scratch/us-stock-research-system/assets/tesla_icon_1024.png")
    )
