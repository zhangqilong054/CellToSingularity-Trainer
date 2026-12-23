import sys, re
sys.path.insert(0, r'C:\Users\18551\.agents\skills\il-toolkit\scripts')
import ildump as I
md = I.Metadata(open(sys.argv[1],'rb').read())
pat = re.compile(sys.argv[3])
out = open(sys.argv[2],'w',encoding='utf-8')
n = md.rows['TypeDef']
tds = [md.row('TypeDef', i) for i in range(1, n+1)]
for i, td in enumerate(tds):
    tname = md.s(td[1]); ns = md.s(td[2])
    full = (ns + '.' + tname) if ns else tname
    if not pat.search(full): continue
    out.write('TYPE %s (ns=%r name=%r)\n' % (full, ns, tname))
    f0 = td[4]; f1 = tds[i+1][4] if i+1 < n else md.rows['Field']+1
    out.write(' fields:\n')
    for rid in range(f0, f1):
        r = md.row('Field', rid)
        out.write('   %-35s %s\n' % (md.s(r[1]), hex(r[0])))
    m0 = td[5]; m1 = tds[i+1][5] if i+1 < n else md.rows['MethodDef']+1
    out.write(' methods:\n')
    for rid in range(m0, m1):
        r = md.row('MethodDef', rid)
        out.write('   %s  (rid=0x%06x flags=%s)\n' % (I.sig_text(md, rid), 0x06000000|rid, hex(r[2])))
out.close()
print('ok')
