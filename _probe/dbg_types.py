import sys
sys.path.insert(0, r'C:\Users\18551\.agents\skills\il-toolkit\scripts')
import ildump as I
md = I.Metadata(open(sys.argv[1],'rb').read())
n = md.rows['TypeDef']
tds = [md.row('TypeDef', i) for i in range(1, n + 1)]
for i, td in enumerate(tds):
    n0 = md.s(td[1]); n1 = md.s(td[2])
    if 'cry' in n0.lower() or 'cry' in n1.lower() or n0 in ('Calculator','LteController','LteBeyond','ItemInfo','DooberStore','GameController','Constants'):
        print(i+1, '|', repr(n0), '|', repr(n1), '|', hex(td[0]))
# print one full row
for i, td in enumerate(tds):
    if md.s(td[1]) == 'Cry':
        print('ROW', i+1, td)
        f0 = td[4]
        f1 = tds[i+1][4] if i+1 < len(tds) else md.rows['Field']+1
        for rid in range(f0, f1):
            r = md.row('Field', rid)
            print('0x%06x %-28s %s [flags=%s]' % (0x04000000|rid, md.s(r[1]), I.sig_text(md, r[2]), hex(r[0])))
        break
