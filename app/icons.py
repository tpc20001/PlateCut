"""圖示（不用 PIL，自己畫 PNG）：深色圓角方塊＋一塊板子＋兩個孔＋粉紅色刀路."""
import struct, zlib, math

_CACHE = {}


def _png(S, px):
    raw = b''.join(b'\x00' + bytes(px[y * S * 4:(y + 1) * S * 4]) for y in range(S))
    def chunk(t, d): return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', S, S, 8, 6, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b'')


def png(S):
    if S in _CACHE: return _CACHE[S]
    px = bytearray(S * S * 4); rad = S * 0.22
    holes = [(0.38, 0.52, 0.075), (0.64, 0.52, 0.075)]
    for y in range(S):
        for x in range(S):
            i = (y * S + x) * 4
            dx = max(rad - x, 0, x - (S - 1 - rad)); dy = max(rad - y, 0, y - (S - 1 - rad))
            if dx * dx + dy * dy > rad * rad: px[i:i + 4] = b'\x0e\x11\x16\x00'; continue
            u, v = x / S, y / S
            t = (u + v) / 2; c = (int(14 + 16 * t), int(20 + 26 * t), int(30 + 40 * t))
            inplate = 0.18 <= u <= 0.82 and 0.30 <= v <= 0.74
            path = (abs(u - 0.15) < 0.022 or abs(u - 0.85) < 0.022) and 0.27 <= v <= 0.77 or (abs(v - 0.27) < 0.022 or abs(v - 0.77) < 0.022) and 0.15 <= u <= 0.85
            if inplate: c = (196, 205, 216)
            for hx, hy, hr in holes:
                if (u - hx) ** 2 + (v - hy) ** 2 < hr * hr: c = (77, 201, 255)
            if path: c = (229, 30, 99)
            px[i:i + 4] = bytes(c) + b'\xff'
    _CACHE[S] = _png(S, px)
    return _CACHE[S]


def ico(sizes=(16, 32, 48, 256)):
    """Windows .ico（裡面放 PNG）."""
    imgs = [png(s) for s in sizes]
    hdr = struct.pack('<HHH', 0, 1, len(imgs)); off = 6 + 16 * len(imgs); ent = b''
    for s, im in zip(sizes, imgs):
        ent += struct.pack('<BBBBHHII', s % 256, s % 256, 0, 0, 1, 32, len(im), off); off += len(im)
    return hdr + ent + b''.join(imgs)
