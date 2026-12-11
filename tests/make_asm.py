"""做測試用的組合件 STEP：BM0101（2 mm）＋ BM0102（同外形、4 mm）。
ASM → SUB ×2、BM0101 ×1、BM0102 ×3；SUB → BM0101 ×2 ⇒ BM0101 ×5、BM0102 ×3.
dup=True：每個用到的地方都存一份實體（有些軟體這樣輸出）."""
import re, sys, pathlib
HERE = pathlib.Path(__file__).parent


def make(dup=False):
    t = (HERE / 'BM0101-20260717.STEP').read_text('latin-1')
    a = t.index('DATA;') + 5; b = t.rindex('ENDSEC;')
    head, body = t[:a], t[a:b]
    ents = [e.strip() for e in re.findall(r'#\d+\s*=.*?;\s*(?=#\d+\s*=|$)', body, re.S)]

    def copy(off, zs, name):
        out = []
        for e in ents:
            e = re.sub(r'#(\d+)', lambda m: f'#{int(m.group(1)) + off}', e)
            if 'CARTESIAN_POINT' in e and zs != 1:
                e = re.sub(r'\(\s*([-\d.E+]+)\s*,\s*([-\d.E+]+)\s*,\s*([-\d.E+]+)\s*\)', lambda m: f'( {m.group(1)}, {m.group(2)}, {float(m.group(3)) * zs!r} )', e)
            e = e.replace("'BM0101-20260717'", f"'{name}'")
            out.append(e)
        return out
    pd1, pd2 = 1171, 1171 + 100000
    lines = copy(0, 1, 'BM0101') + copy(100000, 2, 'BM0102')
    if dup:      # 第二份 BM0101 實體（同一個 PRODUCT 名稱，自己一個 PRODUCT_DEFINITION）
        lines += copy(200000, 1, 'BM0101')
    n = [900000]

    def add(s):
        n[0] += 1; lines.append(f'#{n[0]} = {s} ;'); return n[0]
    def prod(nm):
        p = add(f"PRODUCT ( '{nm}', '{nm}', '', ( #1063 ) )")
        f = add(f"PRODUCT_DEFINITION_FORMATION_WITH_SPECIFIED_SOURCE ( 'ANY', '', #{p}, .NOT_KNOWN. )")
        return add(f"PRODUCT_DEFINITION ( 'UNKNOWN', '', #{f}, #825 )")
    asm, sub = prod('ASM'), prod('SUB')
    def use(par, ch, k):
        for i in range(k): add(f"NEXT_ASSEMBLY_USAGE_OCCURRENCE ( 'N{n[0]}', 'N', '', #{par}, #{ch}, $ )")
    if dup:
        use(asm, pd1, 1); use(asm, pd1 + 200000, 1); use(asm, pd2, 3)
    else:
        use(asm, sub, 2); use(asm, pd1, 1); use(asm, pd2, 3); use(sub, pd1, 2)
    return head + '\n' + '\n'.join(lines) + '\nENDSEC;\nEND-ISO-10303-21;\n'


if __name__ == '__main__':
    out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else HERE / 'ASM_TEST.STEP')
    out.write_text(make('--dup' in sys.argv), 'latin-1'); print(out)
