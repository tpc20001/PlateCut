"""產生測試用的 DXF（selftest 會用）."""
def dxf(ents):
    out = ['0', 'SECTION', '2', 'HEADER', '9', '$INSUNITS', '70', '4', '0', 'ENDSEC', '0', 'SECTION', '2', 'ENTITIES']
    for e in ents: out += [str(x) for x in e]
    return '\n'.join(out + ['0', 'ENDSEC', '0', 'EOF']) + '\n'
def line(a, b, lay='0'): return ['0', 'LINE', '8', lay, '10', a[0], '20', a[1], '11', b[0], '21', b[1]]
def circle(c, r): return ['0', 'CIRCLE', '8', '0', '10', c[0], '20', c[1], '40', r]
def lw(pts, closed=True):
    e = ['0', 'LWPOLYLINE', '8', '0', '90', len(pts), '70', 1 if closed else 0]
    for x, y, b in pts: e += ['10', x, '20', y, '42', b]
    return e
TEST = dxf([
    line((0, 0), (50, 0)), line((50, 0), (50, 30)), line((50, 30), (20, 30)), line((20, 30), (0, 30)), line((0, 30), (0, 0)),   # 外框（上緣斷成兩段）
    line((40, -5), (40, 35)),                     # 穿過外框的線：右邊 10 mm 變一塊（台階）
    line((0, 30), (20, 30)),                      # 重複的線
    circle((10, 15), 3),                          # 孔
    circle((25, 15), 5),                          # 要挖槽的圓
    line((20, 20), (30, 20)),                     # 跟圓相切的線（兩端沒接東西，會被忽略）
    lw([(5, 4, 0), (15, 4, 1), (15, 8, 0), (5, 8, 1)]),   # 長槽（兩端半圓）
    line((60, 0), (70, 0)), line((70, 0), (70, 10)), line((70, 10), (60, 10)), line((60, 10), (60, 0)),   # 第二個零件
])
if __name__ == '__main__':
    import sys; open(sys.argv[1], 'w').write(TEST)
