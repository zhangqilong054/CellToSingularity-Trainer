import sys
sys.path.insert(0, r'C:\Users\18551\.agents\skills\il-toolkit\scripts')
import ildump as I
needles = [n.lower() for n in sys.argv[2:]]
md = I.Metadata(open(sys.argv[1], 'rb').read())
out = []
for i in range(1, md.rows['TypeDef'] + 1):
    r = md.row('TypeDef', i)
    name = md.s(r[2]); ns = md.s(r[1])
    full = (ns + '.' + name) if ns else name
    low = full.lower()
    if not needles or any(n in low for n in needles):
        out.append(full)
open(r'E:\MOD\CellToSingularity-Trainer\_probe\type_search.txt', 'w', encoding='utf-8').write('\n'.join(out))
print(len(out), 'matches')
