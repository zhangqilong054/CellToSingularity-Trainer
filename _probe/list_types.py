import sys
sys.path.insert(0, r'C:\Users\18551\.agents\skills\il-toolkit\scripts')
import ildump as I
md = I.Metadata(open(sys.argv[1],'rb').read())
for i in range(1, md.rows['TypeDef']+1):
    r = md.row('TypeDef', i)
    name = md.s(r[2]); ns = md.s(r[1])
    full = (ns + '.' + name) if ns else name
    if 'debug' in full.lower():
        print(full)
