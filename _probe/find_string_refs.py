import sys
sys.path.insert(0, r'C:\Users\18551\.agents\skills\il-toolkit\scripts')
import ildump as I

path = sys.argv[1]
outpath = sys.argv[2]
kws = [k.lower() for k in sys.argv[3:]]
data = open(path, 'rb').read()
md = I.Metadata(data)

ntypes = md.rows.get('TypeDef', 0)
tds = [md.row('TypeDef', i) for i in range(1, ntypes + 1)]
owner = {}
for i, td in enumerate(tds):
    tname = md.s(td[2])
    ns = md.s(td[1])
    full = (ns + '.' + tname) if ns else tname
    nm = tds[i + 1][5] if i + 1 < len(tds) else md.rows.get('MethodDef', 0) + 1
    for rid in range(td[5], nm):
        owner[rid] = full

def us_at(tok):
    off = tok & 0xFFFFFF
    try:
        return md.us_value(off)
    except Exception:
        return None

lines = []
n = md.rows.get('MethodDef', 0)
for rid in range(1, n + 1):
    r = md.row('MethodDef', rid)
    mname = md.s(r[3])
    body = I.method_body(md, rid)
    if body[2] is None:
        continue
    code = body[2][3]
    found = []
    p = 0
    L = len(code)
    while p + 4 < L:
        if code[p] == 0x72:
            tok = int.from_bytes(code[p + 1:p + 5], 'little')
            if (tok >> 24) == 0x70:
                s = us_at(tok)
                if s:
                    ls = s.lower()
                    if any(k in ls for k in kws):
                        found.append(s)
            p += 5
        else:
            p += 1
    if found:
        uniq = []
        for s in found:
            if s not in uniq:
                uniq.append(s)
        lines.append('%s::%s  =>  %s' % (owner.get(rid, '?'), mname, ' | '.join(uniq)))
with open(outpath, 'w', encoding='utf-8') as f:
    f.write('\n'.join(lines))
print('methods=%d out=%s' % (len(lines), outpath))
