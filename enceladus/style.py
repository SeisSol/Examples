"""The look of the pictures: inks, one hue for a size, two for a sign."""

from matplotlib import colormaps
from matplotlib.colors import LinearSegmentedColormap

INK, SOFT, GRID = "#191919", "#666666", "#e7e7e7"
BLUE = LinearSegmentedColormap.from_list(
    "size-blue",
    ["#f3f8fe", "#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"],
)
ORANGE = LinearSegmentedColormap.from_list(
    "size-orange",
    ["#fef4ee", "#fcd9c6", "#f9b48f", "#f58e58", "#e9662a", "#bf4a13", "#8b330a", "#571e04"],
)
# a sign: blue below zero, red above, gray in the middle
SIGN = LinearSegmentedColormap.from_list(
    "sign", ["#0e3d7e", "#257de0", "#84b9f3", "#efefef", "#f39a9b", "#dc3c3d", "#7e1516"]
)
for c in (BLUE, ORANGE, SIGN):
    if c.name not in colormaps:
        colormaps.register(c)
RC = {
    "font.family": "sans-serif",
    "font.size": 9,
    "text.color": INK,
    "axes.labelcolor": SOFT,
    "axes.edgecolor": "#b5b5b5",
    "axes.linewidth": 0.6,
    "xtick.color": SOFT,
    "ytick.color": SOFT,
    "xtick.major.width": 0.6,
    "ytick.major.width": 0.6,
    "axes.titlesize": 9,
    "axes.titlelocation": "left",
    "figure.dpi": 150,
}
