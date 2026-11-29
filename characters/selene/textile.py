"""Paint Selene's embroidery into the skirt atlas and material mask."""
from PIL import ImageDraw


def paint_astral_ivory_panel(
    draw: ImageDraw.ImageDraw,
    metal: ImageDraw.ImageDraw,
    gold: tuple[int, int, int],
) -> None:
    """Embroider the front of Selene's cylindrical ivory skirt, accounting for UV stretch."""
    draw.polygon([(242, 1198), (270, 1198), (285, 1654), (256, 1742), (227, 1654)],
                 fill=(212, 194, 229, 255))
    draw.line([(242, 1210), (230, 1653), (256, 1733), (282, 1653), (270, 1210)],
              fill=(160, 130, 186, 255), width=2)
    for surface, color in ((draw, (*gold, 255)), (metal, 195)):
        surface.ellipse((237, 1440, 275, 1570), outline=color, width=2)
        for x, y, rx, ry in ((256, 1505, 15, 55), (256, 1340, 5, 16), (256, 1658, 7, 23),
                             (242, 1408, 3, 10), (270, 1600, 3, 10)):
            surface.polygon([(x, y-ry), (x+2, y-7), (x+rx, y), (x+2, y+7),
                             (x, y+ry), (x-2, y+7), (x-rx, y), (x-2, y-7)], fill=color)
