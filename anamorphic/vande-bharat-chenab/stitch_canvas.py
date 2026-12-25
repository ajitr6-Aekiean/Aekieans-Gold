"""Join the two LED face renders into the single unwrapped canvas (LEFT 7 m | RIGHT 4.5 m)
that the LED processor expects, and draw an optional seam/frame guide copy.
usage: python stitch_canvas.py LED_LEFT.png LED_RIGHT.png out.png"""
import sys
from PIL import Image, ImageDraw
L, R, out = Image.open(sys.argv[1]).convert("RGB"), Image.open(sys.argv[2]).convert("RGB"), sys.argv[3]
c = Image.new("RGB", (L.width + R.width, max(L.height, R.height)))
c.paste(L, (0, 0)); c.paste(R, (L.width, 0)); c.save(out)
g = c.copy(); d = ImageDraw.Draw(g)
d.line([(L.width, 0), (L.width, g.height)], fill=(0, 255, 255), width=3)
d.text((20, 20), f"LEFT 7.0 m  {L.width}x{L.height}px", fill=(0, 255, 255))
d.text((L.width + 20, 20), f"RIGHT 4.5 m  {R.width}x{R.height}px", fill=(0, 255, 255))
g.save(out.replace(".png", "_GUIDE.png"))
print("canvas", c.size)
