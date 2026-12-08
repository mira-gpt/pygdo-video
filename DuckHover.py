"""Hit-test the duck's layout rectangle even while its image is transparent."""


def duck_hovered(pointer, window, canvas, duck):
    x, y = pointer
    origin_x, origin_y = window
    width, height = canvas
    duck_x, duck_y, duck_width, duck_height = duck
    x, y = (x - origin_x) * 640 / width, (y - origin_y) * 360 / height
    return (0 <= x < 640 and 0 <= y < 360
            and duck_x <= x < duck_x + duck_width and duck_y <= y < duck_y + duck_height)
