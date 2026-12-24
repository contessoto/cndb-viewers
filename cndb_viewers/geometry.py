"""One finite coordinate slot per locus. A mask, never the slot, determines visibility."""
from dataclasses import dataclass
from pathlib import Path
import numpy as np

PALETTE = dict(A="#d22e35", A1="#d22e35", A2="#ff942d", B="#235dcc",
               B1="#75cbc9", B2="#235dcc", B3="#8335b9", B4="#00a7cc", Other="#989898")
GRADIENTS = {
    "Spectrum": ["#0034f6", "#0076ef", "#00a9be", "#16bb67", "#87c43a",
                 "#e1c32a", "#ffa627", "#fa5c26", "#e42229", "#a50023"],
    "Viridis": ["#440154", "#3b528b", "#21918c", "#5ec962", "#fde725"],
    "Cool to warm": ["#3956b0", "#82b9e8", "#eeeeee", "#f49774", "#ad172b"],
}
GREEN = ("#ffffff #e2f1e8 #c5e3d2 #a8d5bc #8bc7a6 #6eb990 #51ab7a "
         "#349d64 #178f4e #00843d").split()


@dataclass
class Scene:
    name: str
    xyz: np.ndarray
    types: tuple
    visible: np.ndarray
    links: np.ndarray
    rgb: np.ndarray
    radius: float
    style: str
    opacity: float
    observed: np.ndarray
    genomic: object = None
    samples: int = 5
    chains: object = None
    object_name: str = ""


def rgb(color):
    return np.array(list(bytes.fromhex(color.lstrip("#"))), np.float32) / 255


def ramp(stops, fraction):
    colors = np.array([rgb(s) for s in stops])
    x = np.linspace(0, 1, len(colors))
    return np.column_stack([np.interp(fraction, x, c) for c in colors.T]).astype(np.float32)


def track_colors(track, mode, low, high, start, end):
    if not (0 <= low < high < float('inf')) or (mode == "Rank" and high > 9):
        raise ValueError("Choose 0 ≤ Min < Max. Rank ends at 9.")
    values = track["levels" if mode == "Rank" else "signals"]
    fraction = np.clip((values.astype(float) - low) / (high - low), 0, 1)
    if mode == "Signal":
        fraction = np.floor(31 * fraction + .5) / 31
    stops = GREEN if mode == "Rank" and (start, end) == (GREEN[0], GREEN[-1]) else [start, end]
    return ramp(stops, fraction)


def spacing(frame):
    lengths = np.linalg.norm(np.diff(frame["xyz"], axis=0)[frame["links"]], axis=1)
    lengths = np.sort(lengths[lengths > 0][:256])
    return float(lengths[len(lengths)//2]) if len(lengths) else 1.


def make_scene(name, info, frame, scale, style="Smooth", width=1., opacity=1.,
               color="Index", show="All", gradient="Spectrum", palette=PALETTE,
               track_rgb=None, samples=5):
    types = tuple(info["types"])
    labels = np.array([t if t in PALETTE else "Other" for t in types])
    groups = np.array([t[0] if t != "Other" else t for t in labels])
    visible = frame["observed"].copy()
    if show != "All":
        visible &= (groups if show in ("A", "B", "Other") else labels) == show
    links = frame["links"] & visible[:-1] & visible[1:]
    if color == "Track":
        if track_rgb is None or len(track_rgb) != len(types):
            raise ValueError("Load a matching track first.")
        colors = track_rgb
    elif color == "Index":
        colors = ramp(GRADIENTS[gradient], np.linspace(0, 1, len(types)))
    else:
        keys = groups if color == "A/B" else labels
        colors = np.empty((len(types), 3), np.float32)
        for label, value in palette.items():
            colors[keys == label] = rgb(value)
    radius = scale * width * (.36 if style == "Beads" else .45)
    return Scene(name, frame["xyz"], types, visible, links, colors, radius, style,
                 opacity, frame["observed"], info.get("genomic"), samples, info.get("chains"))


def _spline(points, colors, steps):
    # Uniform cubic B-spline with the VMD reader's clamped start and site ownership.
    n = len(points)
    i = np.arange(n * steps + 1)
    t = (i % steps) / steps
    u = 1 - t
    weights = np.stack((u**3, 4-6*t*t+3*t**3, 4-6*u*u+3*u**3, t**3), axis=1) / 6
    indices = np.clip((i//steps - 2)[:, None] + np.arange(4), 0, n-1)
    path = np.einsum("ij,ijk->ik", weights, points[indices])
    owners = np.maximum(0, (i+steps//2)//steps-1)
    return path.astype(np.float32), colors[owners]


def segments(scene):
    """Split before sampling. Filters, chain breaks and unobserved sites never form bridges."""
    starts = np.flatnonzero(scene.visible & ~np.r_[False, scene.links])
    ends = np.flatnonzero(scene.visible & ~np.r_[scene.links, False]) + 1
    result = []
    for first, last in zip(starts, ends):
        points, colors = scene.xyz[first:last], scene.rgb[first:last]
        if scene.style == "Smooth" and last - first >= 3:
            points, colors = _spline(points, colors, scene.samples)
        if len(points) > 1:
            keep = np.r_[True, np.any(np.diff(points, axis=0) != 0, axis=1)]
            points, colors = points[keep], colors[keep]
        result.append((points, colors))
    return result


def load_scene(path, trajectory=""):
    from .catalog import source_name
    from .reader import Reader
    r = Reader()
    try:
        info = r.open(str(path), trajectory)
        frame = r.frame(0)
        return make_scene(trajectory.strip("/") or Path(source_name(path)).stem, info, frame, spacing(frame))
    finally:
        r.close()
