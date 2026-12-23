import sys
sys.stdout = open(r'E:\MOD\CellToSingularity-Trainer\_probe\find_typespec.out.txt','w',encoding='utf-8')
sys.path.insert(0, r'C:\Users\18551\.agents\skills\il-toolkit\scripts')
import ildump as I
dll = r'D:\Program Files (x86)\Steam\steamapps\common\Cell to Singularity\CellToSingularity_Data\Managed\Assembly-CSharp.dll'
md = I.Metadata(open(dll,'rb').read())
nt = md.rows['TypeDef']
tds = [md.row('TypeDef', i) for i in range(1, nt+1)]
for i, td in enumerate(tds, 1):
    name = md.s(td[1]); ns = md.s(td[2])
    full = (ns + '.' + name) if ns else name
    if 'typespec' in full.lower() or 'singleton' in full.lower():
        print('TYPE', i, repr(full), 'fields', td[4], '-', (tds[i][4] if i < len(tds) else md.rows['Field']+1), 'methods', td[5], '-', (tds[i][5] if i < len(tds) else md.rows['MethodDef']+1))
        nf = tds[i][4] if i < len(tds) else md.rows['Field']+1
        nm = tds[i][5] if i < len(tds) else md.rows['MethodDef']+1
        for rid in range(td[4], nf):
            try:
                r = md.row('Field', rid)
                sig = md.s(r[1])
                blob = md.blobval(r[2])
                t,_ = I._type_at(md, blob, 1)
                print('  FIELD', hex(rid), sig, t, 'attr', hex(r[0]))
            except Exception as e:
                print('  FIELD err', rid, e)
        for rid in range(td[5], nm):
            try:
                r = md.row('MethodDef', rid)
                print('  METHOD', hex(rid), md.s(r[3]), hex(r[0]))
            except Exception as e:
                print('  METHOD err', rid, e)
