from __future__ import annotations

import colorsys
from collections import Counter
from collections.abc import Iterable

from thesis_allocation.vocabulary import RANK_BUCKETS, RANK_ORDER, bucket_rank
from thesis_allocation.vocabulary import natural_sort_key as natural_sort_key

GREY = "#9AA0A6"

MISSING_CATEGORIES = frozenset({"", "UNASSIGNED"})

ACCENT_COLOR = "#4C78A8"

MIN_COLOR_DISTANCE = 60.0

RANK_COLORS: dict[int | None, str] = dict(
    zip(RANK_ORDER, ("#1A9850", "#91CF60", "#FEE08B", "#FC8D59", "#D73027", GREY), strict=True)
)

RANK_BUCKET_COLORS: dict[str, str] = {b: RANK_COLORS[bucket_rank(b)] for b in RANK_BUCKETS}


_BANDS: tuple[tuple[float, float], ...] = (
    (0.32, 0.62),
    (0.46, 0.68),
    (0.58, 0.55),
    (0.40, 0.45),
)

_GOLDEN_ANGLE = 0.618033988749895


def _accent_hue() -> float:
    r, g, b = (int(ACCENT_COLOR[i : i + 2], 16) / 255 for i in (1, 3, 5))
    hue, _light, _sat = colorsys.rgb_to_hls(r, g, b)
    return hue


def _rgb_distance(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    return (sum((x - y) ** 2 for x, y in zip(a, b, strict=True))) ** 0.5


def category_colors(n: int) -> list[str]:
    if n <= 0:
        return []
    base_hue = _accent_hue()
    min_dist = MIN_COLOR_DISTANCE
    while True:
        picked: list[tuple[int, int, int]] = []
        step = 0
        while len(picked) < n and step < 8192:
            hue = (base_hue + step * _GOLDEN_ANGLE) % 1.0
            lightness, saturation = _BANDS[step % len(_BANDS)]
            rgb = colorsys.hls_to_rgb(hue, lightness, saturation)
            candidate = tuple(int(round(c * 255)) for c in rgb)
            if all(_rgb_distance(candidate, p) >= min_dist for p in picked):
                picked.append(candidate)
            step += 1
        if len(picked) == n:
            return [f"#{r:02X}{g:02X}{b:02X}" for r, g, b in picked]
        min_dist = max(12.0, min_dist * 0.7)


def category_color_map(categories: Iterable[str]) -> dict[str, str]:
    real = sorted({c for c in categories if c not in MISSING_CATEGORIES}, key=natural_sort_key)
    colors = iter(category_colors(len(real)))
    mapping: dict[str, str] = {c: next(colors) for c in real}
    mapping.update({missing: GREY for missing in MISSING_CATEGORIES})
    return mapping


def rgba(color: str, alpha: float) -> str:
    color = color.strip()
    if color.startswith("#"):
        r = int(color[1:3], 16)
        g = int(color[3:5], 16)
        b = int(color[5:7], 16)
    else:
        parts = color[color.index("(") + 1 : color.index(")")].split(",")
        r, g, b = (int(p) for p in parts[:3])
    return f"rgba({r}, {g}, {b}, {max(0.0, min(1.0, alpha)):.3f})"


def dominant_rank(ranks: list[int | None]) -> int | None:
    counts = Counter(ranks)
    return min(counts, key=lambda r: (-counts[r], r is None, r if r is not None else 0))
