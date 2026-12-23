"""Where a camera's lenses' pictures are on its page: an admin's arrangement, as the lenses are on the device (a
dual camera's two halves of one view, a four-lens camera's left, middle, right and lower ones). A grid of `columns`
columns; each lens at its column and row, `w` columns wide; cells may stay empty. Every browser shows it alike."""

MAX_COLUMNS = 6
MAX_ROWS = 12


def clean_layout(layout, channels):
    """The layout checked against the device's camera channels (a set of their indexes): a clean copy, or
    ValueError. Every lens once, inside the grid, no two on the same cell."""
    if not isinstance(layout, dict) or set(layout) - {"columns", "lenses"}:
        raise ValueError("A layout is {columns, lenses}")
    columns, lenses = layout.get("columns"), layout.get("lenses")
    if type(columns) is not int or not 1 <= columns <= MAX_COLUMNS:
        raise ValueError("columns: 1-%d" % MAX_COLUMNS)
    if not isinstance(lenses, list) or len(channels) < 2 or len(lenses) != len(channels):
        raise ValueError("Every lens of a camera with more lenses, once")
    clean, taken = [], set()
    for item in lenses:
        if not isinstance(item, dict) or set(item) - {"channel", "x", "y", "w"} \
                or not all(type(item.get(name)) is int for name in ("channel", "x", "y", "w")):
            raise ValueError("A lens is {channel, x, y, w} (whole numbers)")
        channel, x, y, w = item["channel"], item["x"], item["y"], item["w"]
        if channel not in channels or any(other["channel"] == channel for other in clean):
            raise ValueError("Unknown or repeated lens: %s" % channel)
        if not (0 <= x and 1 <= w and x + w <= columns and 0 <= y < MAX_ROWS):
            raise ValueError("Lens %s is outside the grid" % channel)
        cells = {(column, y) for column in range(x, x + w)}
        if cells & taken:
            raise ValueError("Two lenses on one place")
        taken |= cells
        clean.append({"channel": channel, "x": x, "y": y, "w": w})
    return {"columns": columns, "lenses": clean}
