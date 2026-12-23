import sys, re
sys.path.insert(0, r'C:\Users\18551\.agents\skills\il-toolkit\scripts')
import ildump as I
md = I.Metadata(open(sys.argv[1],'rb').read())
n = md.rows['TypeDef']
tds = [md.row('TypeDef', i) for i in range(1, n + 1)]
method_owner = {}
for i, td in enumerate(tds):
    tname = md.s(td[2]); ns = md.s(td[1])
    full = (ns + '.' + tname) if ns else tname
    nm = tds[i+1][5] if i+1 < len(tds) else md.rows['MethodDef']+1
    for rid in range(td[5], nm):
        method_owner[rid] = full
kw = sys.argv[2].split(',')
for rid in range(1, md.rows['MethodDef']+1):
    r = md.row('MethodDef', rid)
    m = md.s(r[3])
    t = method_owner.get(rid,'?')
    for k in kw:
        if k.lower() in m.lower() or k.lower() in t.lower():
            print('%s::%s' % (t, m))
            break
