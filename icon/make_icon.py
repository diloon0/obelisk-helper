"""Draws the Obelisk Helper icon: a stone obelisk with a glowing rune, a snowflake, on a night-blue tile."""
import math, sys
from PIL import Image, ImageDraw, ImageFilter

S = 1024                                   # draw big, scale down (smooth edges at every size)

def snowflake(d, cx, cy, r, w, col):
    for k in range(6):
        a = math.pi / 2 + k * math.pi / 3
        x1, y1 = cx + r * math.cos(a), cy - r * math.sin(a)
        d.line([(cx, cy), (x1, y1)], fill=col, width=w)
        for f in (0.55,):                  # side branches
            bx, by = cx + r * f * math.cos(a), cy - r * f * math.sin(a)
            for s in (-1, 1):
                b = a + s * math.pi / 4
                d.line([(bx, by), (bx + r * 0.32 * math.cos(b), by - r * 0.32 * math.sin(b))], fill=col, width=w)
    d.ellipse([cx - w, cy - w, cx + w, cy + w], fill=col)

def draw():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    # tile: rounded square with a vertical night gradient
    tile = Image.new("RGBA", (S, S))
    td = ImageDraw.Draw(tile)
    for y in range(S):
        t = y / S
        td.line([(0, y), (S, y)], fill=(int(30 + 20 * t), int(36 + 10 * t), int(78 - 20 * t), 255))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([8, 8, S - 8, S - 8], radius=180, fill=255)
    img.paste(tile, (0, 0), mask)
    d = ImageDraw.Draw(img)
    # snowy ground
    d.ellipse([110, 780, 914, 1000], fill=(214, 232, 248, 255))
    # glow behind the obelisk
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse([300, 220, 724, 900], fill=(90, 210, 255, 110))
    glow = glow.filter(ImageFilter.GaussianBlur(70))
    img = Image.alpha_composite(img, Image.composite(glow, Image.new("RGBA", (S, S)), mask))
    d = ImageDraw.Draw(img)
    # obelisk: tapered shaft + pyramid tip, lit side and shadow side
    cx, top_y, base_y = 512, 120, 870
    tip_y = 255
    shaft_top, shaft_base = 125, 200            # half-widths
    left = [(cx - shaft_top, tip_y), (cx, top_y), (cx, base_y), (cx - shaft_base, base_y)]
    right = [(cx, top_y), (cx + shaft_top, tip_y), (cx + shaft_base, base_y), (cx, base_y)]
    d.polygon(left, fill=(196, 186, 222, 255))
    d.polygon(right, fill=(132, 120, 170, 255))
    d.line([(cx - shaft_top, tip_y), (cx + shaft_top, tip_y)], fill=(70, 62, 100, 255), width=10)
    d.polygon([(cx - shaft_top, tip_y), (cx, top_y), (cx + shaft_top, tip_y)], outline=(60, 52, 90, 255), width=10)
    d.polygon([(cx - shaft_top, tip_y), (cx + shaft_top, tip_y), (cx + shaft_base, base_y), (cx - shaft_base, base_y)],
              outline=(60, 52, 90, 255), width=12)
    # glowing rune (a snowflake) carved into the shaft
    rune = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    snowflake(ImageDraw.Draw(rune), cx, 560, 150, 34, (120, 230, 255, 255))
    halo = rune.filter(ImageFilter.GaussianBlur(22))
    img = Image.alpha_composite(img, halo)
    img = Image.alpha_composite(img, halo)
    img = Image.alpha_composite(img, rune)
    snowflake(ImageDraw.Draw(img), cx, 560, 150, 14, (235, 252, 255, 255))
    # a gold spark at the tip
    d = ImageDraw.Draw(img)
    sx, sy, r = cx, top_y - 2, 58
    d.polygon([(sx, sy - r), (sx + r * 0.28, sy - r * 0.28), (sx + r, sy), (sx + r * 0.28, sy + r * 0.28),
               (sx, sy + r), (sx - r * 0.28, sy + r * 0.28), (sx - r, sy), (sx - r * 0.28, sy - r * 0.28)],
              fill=(255, 214, 90, 255))
    return img

big = draw()
out = sys.argv[1]
sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
frames = [big.resize((n, n), Image.LANCZOS) for n in sizes]
frames[-1].save(out + ".ico", sizes=[(n, n) for n in sizes], append_images=frames[:-1])
big.resize((256, 256), Image.LANCZOS).save(out + ".png")
# preview sheet at real sizes, on light and dark
sheet = Image.new("RGBA", (700, 300), (240, 240, 240, 255))
x = 10
for n in (16, 24, 32, 48, 64, 128, 256):
    f = big.resize((n, n), Image.LANCZOS)
    sheet.alpha_composite(f, (x, 10)); sheet.alpha_composite(f, (x, 280 - n)) if n <= 128 else None
    x += n + 12
dark = Image.new("RGBA", (700, 120), (32, 32, 32, 255))
x = 10
for n in (16, 24, 32, 48, 64):
    dark.alpha_composite(big.resize((n, n), Image.LANCZOS), (x, 30)); x += n + 20
sheet.paste(dark, (0, 180))
sheet.save(sys.argv[2])
