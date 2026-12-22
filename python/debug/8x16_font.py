# fashion16_to_gba8x16.py
# pip install freetype-py pillow
import freetype
from PIL import Image

INK, BG = 3, 0x11

def ft_render_mono(face, ch, px_size=16, cell_size=None):
    """
    cell_size: 可选 (width, height)，如 (8, 12) 表示指定 8×12 格；不传则仅用 px_size 作为高度、宽度由字体比例决定。
    """
    if cell_size is not None:
        cw, ch_h = cell_size
        face.set_pixel_sizes(cw, ch_h)
    else:
        face.set_pixel_sizes(0, px_size)
    face.load_char(ch, freetype.FT_LOAD_RENDER | freetype.FT_LOAD_TARGET_MONO)
    bmp = face.glyph.bitmap
    w, h = bmp.width, bmp.rows
    buf = bmp.buffer
    pitch = bmp.pitch

    px = [[0]*w for _ in range(h)]
    for y in range(h):
        row = buf[y*pitch:(y+1)*pitch]
        for x in range(w):
            byte = row[x >> 3]
            bit = (byte >> (7 - (x & 7))) & 1
            px[y][x] = bit
    return px, w, h


def ft_render_mono_metrics(face, ch, px_size=12):
    """按原生像素尺寸渲染单色字形，并保留基线定位所需的度量。"""
    face.set_pixel_sizes(0, px_size)
    face.load_char(ch, freetype.FT_LOAD_RENDER | freetype.FT_LOAD_TARGET_MONO)
    glyph = face.glyph
    bmp = glyph.bitmap
    px = [
        [
            (bmp.buffer[y * bmp.pitch + (x >> 3)] >> (7 - (x & 7))) & 1
            for x in range(bmp.width)
        ]
        for y in range(bmp.rows)
    ]
    return (
        px,
        bmp.width,
        bmp.rows,
        glyph.bitmap_left,
        glyph.bitmap_top,
        glyph.advance.x / 64,
    )


def blit_baseline(src, sw, sh, left, top, baseline=12, dw=8, dh=16, xoff=0):
    """按字体基线把单色字形放入目标格，不缩放或重采样笔画。"""
    dst = [[0] * dw for _ in range(dh)]
    ox = left + xoff
    oy = baseline - top
    for y in range(sh):
        ty = oy + y
        if not 0 <= ty < dh:
            continue
        for x in range(sw):
            tx = ox + x
            if 0 <= tx < dw:
                dst[ty][tx] = src[y][x]
    return dst


def ft_render_gray(face, ch, px_size=16):
    """按 16px 灰度栅格化字形，返回覆盖度、尺寸及基线定位信息。"""
    face.set_pixel_sizes(0, px_size)
    face.load_char(ch, freetype.FT_LOAD_RENDER)
    glyph = face.glyph
    bmp = glyph.bitmap
    rows = [
        list(bmp.buffer[y * bmp.pitch : y * bmp.pitch + bmp.width])
        for y in range(bmp.rows)
    ]
    return rows, bmp.width, bmp.rows, glyph.bitmap_left, glyph.bitmap_top, glyph.advance.x / 64


def _trim_horizontal(rows, left, limit=16):
    """宽于目标格时只裁掉左右两侧覆盖度较低的列，避免丢掉边缘笔画。"""
    rows = [list(row) for row in rows]
    while rows and len(rows[0]) > limit:
        left_ink = sum(row[0] for row in rows)
        right_ink = sum(row[-1] for row in rows)
        if left_ink <= right_ink:
            rows = [row[1:] for row in rows]
            left += 1
        else:
            rows = [row[:-1] for row in rows]
    return rows, left


def _trim_vertical(rows, top, limit=16):
    """高于目标格时移除覆盖度最低的扫描行，尽量保住括号等字形的上下端。"""
    rows = [list(row) for row in rows]
    while len(rows) > limit:
        index = min(range(len(rows)), key=lambda y: sum(rows[y]))
        rows.pop(index)
        if index == 0:
            top -= 1
    return rows, top


def gray_to_8x16(rows, width, height, left, top, advance, threshold=0.24, baseline=14):
    """把 16px 灰度字形压成 8x16 点阵。

    横向每两列取平均覆盖度后按阈值二值化，比直接 OR 更少粘连和断笔；
    同时按字体基线定位，保留弯引号、逗号、句号等标点原本的上下位置。
    """
    if width <= 0 or height <= 0:
        return [[0] * 8 for _ in range(16)]
    rows = [list(row[:width]) for row in rows[:height]]
    rows, left = _trim_horizontal(rows, left)
    rows, top = _trim_vertical(rows, top)
    width = len(rows[0])
    height = len(rows)

    advance = min(16.0, max(0.0, advance))
    origin_x = (16 - int(round(advance))) // 2 if advance < 16 else 0
    ox = origin_x + left
    if ox < 0:
        ox = 0
    if ox + width > 16:
        ox = 16 - width

    oy = baseline - top
    if oy + height > 16:
        oy = 16 - height
    if oy < 0:
        oy = 0

    canvas = [[0] * 16 for _ in range(16)]
    for y, row in enumerate(rows):
        ty = oy + y
        if not 0 <= ty < 16:
            continue
        for x, value in enumerate(row):
            tx = ox + x
            if 0 <= tx < 16:
                canvas[ty][tx] = value

    cutoff = threshold * 510.0
    out = [[0] * 8 for _ in range(16)]
    for y in range(16):
        for x in range(8):
            out[y][x] = 1 if canvas[y][2 * x] + canvas[y][2 * x + 1] >= cutoff else 0
    return out


def gray_to_8x16_supersampled(
    rows,
    width,
    height,
    left,
    top,
    advance,
    ppem=32,
    threshold=0.18,
    baseline=14,
):
    """把 32px 灰度字形按区域覆盖度降采样为 8x16 点阵。

    32px 字形每个输出像素对应 4x2 的覆盖度区域。先去掉小字号 hinting 的
    行抖动，再把细笔画按覆盖率压成 1px，既减重又尽量保持笔画连续。
    """
    if width <= 0 or height <= 0:
        return [[0] * 8 for _ in range(16)]
    rows = [list(row[:width]) for row in rows[:height]]
    rows, left = _trim_horizontal(rows, left, ppem)
    rows, top = _trim_vertical(rows, top, ppem)
    width = len(rows[0])
    height = len(rows)

    advance = min(float(ppem), max(0.0, advance))
    origin_x = (ppem - int(round(advance))) // 2 if advance < ppem else 0
    ox = origin_x + left
    if ox < 0:
        ox = 0
    if ox + width > ppem:
        ox = ppem - width

    baseline_src = round(baseline * ppem / 16)
    oy = baseline_src - top
    if oy + height > ppem:
        oy = ppem - height
    if oy < 0:
        oy = 0

    canvas = [[0] * ppem for _ in range(ppem)]
    for y, row in enumerate(rows):
        ty = oy + y
        if not 0 <= ty < ppem:
            continue
        for x, value in enumerate(row):
            tx = ox + x
            if 0 <= tx < ppem:
                canvas[ty][tx] = value

    out = [[0] * 8 for _ in range(16)]
    for out_y in range(16):
        y0 = out_y * ppem // 16
        y1 = (out_y + 1) * ppem // 16
        for out_x in range(8):
            x0 = out_x * ppem // 8
            x1 = (out_x + 1) * ppem // 8
            total = 0
            count = (y1 - y0) * (x1 - x0)
            for sy in range(y0, y1):
                for sx in range(x0, x1):
                    total += canvas[sy][sx]
            out[out_y][out_x] = 1 if total / (count * 255.0) >= threshold else 0
    return out

def blit_center(src, sw, sh, dw, dh, xoff=0, yoff=0):
    dst = [[0]*dw for _ in range(dh)]
    ox = (dw - sw)//2 + xoff
    oy = (dh - sh)//2 + yoff
    for y in range(sh):
        ty = oy + y
        if 0 <= ty < dh:
            row = src[y]
            for x in range(sw):
                tx = ox + x
                if 0 <= tx < dw:
                    dst[ty][tx] = row[x]
    return dst

def compress_16w_to_8w(src16x16, mode="or"):
    """
    把 16x16 压成 8x16：每 2 列合并成 1 列
    mode:
      - "or"  : 2列任意有墨就算有（推荐，细线更不容易丢）
      - "and" : 2列都要有才算有（更细但容易断）
      - "major": 2列>=1 算有（等价 or，留个口子以后扩）
    """
    return compress_16w_to_8w_h(src16x16, height=16, mode=mode)


def compress_16w_to_8w_h(src_16wide, height, mode="or"):
    """把 16×height 压成 8×height：每 2 列合并成 1 列。"""
    out = [[0] * 8 for _ in range(height)]
    for y in range(height):
        for x in range(8):
            a = src_16wide[y][2 * x]
            b = src_16wide[y][2 * x + 1]
            if mode == "and":
                out[y][x] = 1 if (a and b) else 0
            else:
                out[y][x] = 1 if (a or b) else 0
    return out


def scale_8x12_to_8x16(grid_8x12):
    """将 8×12 点阵最近邻缩放到 8×16。"""
    out = [[0] * 8 for _ in range(16)]
    for y in range(16):
        sy = int(y * 12 / 16)
        if sy >= 12:
            sy = 11
        out[y] = grid_8x12[sy][:]
    return out


def pad_8x12_to_8x16(grid_8x12):
    """将 8×12 点阵垂直居中填充到 8×16（上下各 2 行空白）。"""
    out = [[0] * 8 for _ in range(16)]
    for y in range(12):
        out[y + 2][:] = grid_8x12[y]
    return out

def tile01_to_gba4bpp(tile01_8x8, ink=3, bg=BG):
    ink &= 0xF
    bg &= 0xF
    out = bytearray()
    for y in range(8):
        for x in range(0, 8, 2):
            p0 = ink if tile01_8x8[y][x] else bg
            p1 = ink if tile01_8x8[y][x+1] else bg
            out.append(((p1 & 0xF) << 4) | (p0 & 0xF))
    return bytes(out)

def glyph8x16_to_gba4bpp(g8x16, ink=3, bg=BG):
    top = [row[:] for row in g8x16[:8]]
    bot = [row[:] for row in g8x16[8:]]
    return tile01_to_gba4bpp(top, ink, bg) + tile01_to_gba4bpp(bot, ink, bg)

def make_preview_8x16(glyphs01, cols=32, scale=8):
    rows = (len(glyphs01) + cols - 1)//cols
    img = Image.new("L", (cols*8, rows*16), 0)
    for i, g in enumerate(glyphs01):
        tx, ty = (i % cols)*8, (i//cols)*16
        for y in range(16):
            for x in range(8):
                if g[y][x]:
                    img.putpixel((tx+x, ty+y), 255)
    return img.resize((img.width*scale, img.height*scale), Image.NEAREST)

def hex_dump(data: bytes):
    return " ".join(f"{b:02X}" for b in data)

def main():
    # 改成你下载的 FashionBitmap16 字体文件名
    font_path = "FashionBitmap16_0.092.ttf"

    # 要导出的字符
    chars = "这里是"
    out_prefix = "fb16_8x16"

    face = freetype.Face(font_path)

    out_bin = bytearray()
    glyphs01 = []

    for ch in chars:
        px, w, h = ft_render_mono(face, ch, px_size=16)
        canvas16 = blit_center(px, w, h, 16, 16)          # 贴到 16x16
        g8x16 = compress_16w_to_8w(canvas16, mode="or")   # 16->8 压缩
        glyphs01.append(g8x16)

        out_bin += glyph8x16_to_gba4bpp(g8x16, INK, BG)   # 64 bytes/char

    with open(out_prefix + ".bin", "wb") as f:
        f.write(out_bin)

    make_preview_8x16(glyphs01).save(out_prefix + "_preview.png")
    print("Preview:", out_prefix + "_preview.png")
    print("BIN:", out_prefix + ".bin", f"({len(out_bin)} bytes)")

    # 每个字 dump 一下 64 bytes
    offset = 0
    for ch in chars:
        chunk = out_bin[offset:offset+64]
        offset += 64
        print(f"CHAR '{ch}' U+{ord(ch):04X} (64 bytes)")
        print(hex_dump(chunk))
        print()

if __name__ == "__main__":
    main()
