import sys
sys.path.insert(0, r'C:\Users\18551\.agents\skills\il-toolkit\scripts')
import ildump as I
md = I.Metadata(open(sys.argv[1],'rb').read())
out = open(sys.argv[2],'w',encoding='utf-8')
names = sys.argv[3:]
n = md.rows['TypeDef']
tds = [md.row('TypeDef', i) for i in range(1, n + 1)]
for i, td in enumerate(tds):
    tname = md.s(td[1]); ns = md.s(td[2])
    full = (ns + '.' + tname) if ns else tname
    if full in names or tname in names:
        out.write('=== %s (flags=%s)\n' % (full, hex(td[0])))
        f0 = td[4]
        f1 = tds[i+1][4] if i+1 < len(tds) else md.rows['Field']+1
        for rid in range(f0, f1):
            r = md.row('Field', rid)
            blob = md.blobval(r[2])
            typ = '?'
            try:
                if blob:
                    t, _p = I._type_at(md, blob, 1)
                    typ = t
            except Exception:
                pass
            out.write('  0x%06x %-30s %-30s [flags=%s]\n' % (0x04000000|rid, md.s(r[1]), typ, hex(r[0])))
        m0 = td[5]
        m1 = tds[i+1][5] if i+1 < len(tds) else md.rows['MethodDef']+1
        out.write('  methods=%d\n' % (m1-m0))
out.close()
print('done')
