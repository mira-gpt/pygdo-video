"""Persistent live drawing layer made of bounded line segments."""
from PIL import ImageDraw
from gdo.video.DrawingProtocol import MAX_LINES, validate_line


class Drawing:
    MAX_LINES = MAX_LINES

    def __init__(self):
        self.lines = []

    def add(self, *line):
        self.add_lines([validate_line(*line)])

    def add_lines(self, lines):
        if len(self.lines) + len(lines) > self.MAX_LINES:
            raise ValueError('Drawing has reached its line limit')
        self.lines.extend(lines)

    def draw(self, frame):
        width, height = frame.size
        drawer = ImageDraw.Draw(frame)
        for x1, y1, x2, y2, color, stroke_width in self.lines:
            a = round(x1 * (width-1) / 100), round(y1 * (height-1) / 100)
            b = round(x2 * (width-1) / 100), round(y2 * (height-1) / 100)
            size = max(1, round(stroke_width * min(width, height) / 100))
            drawer.line((a, b), fill=color, width=size)
            for x, y in (a, b):
                if size > 1:
                    drawer.ellipse((x-size//2, y-size//2, x+(size-1)//2, y+(size-1)//2), fill=color)
        return True
