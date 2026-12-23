import sys, struct
sys.path.insert(0, r'C:\Users\18551\.agents\skills\il-toolkit\scripts')
import ildump as I
out = open(r'E:\MOD\CellToSingularity-Trainer\_probe\bigdouble_const.out.txt','w',encoding='utf-8')
dll = r'D:\Program Files (x86)\Steam\steamapps\common\Cell to Singularity\CellToSingularity_Data\Managed\Assembly-CSharp.dll'
md = I.Metadata(open(dll,'rb').read())
# map field rid -> owner::name
fmap = {}
n = md.rows['TypeDef']
for i in range(1, n+1):
    td = md.row('TypeDef', i)
    name = md.full_typename(md.s(td[2]), md.s(td[1]))
    nxt = md.row('TypeDef', i+1)[4] if i < n else md.rows['Field']+1
    for rid in range(td[4], nxt):
        fmap[rid] = name + '::' + md.s(md.row('Field', rid)[1])
for i in range(1, md.rows.get('Constant',0)+1):
    c = md.row('Constant', i)
    tok = md.coded_token(c[2], 'HasConstant')
    rid = tok & 0xFFFFFF
    table = tok >> 24
    if table != 0x04: continue
    nm = fmap.get(rid,'?')
    if 'BigDouble' not in nm: continue
    blob = md.blobval(c[3])
    typ = c[0] & 0x1F
    if len(blob) == 8: val = struct.unpack('<Q', blob)[0]
    elif len(blob) == 4: val = struct.unpack('<I', blob)[0]
    elif len(blob) == 1: val = blob[0]
    else: val = blob.hex()
    out.write('%s type=%d raw=%s hex=%s\n' % (nm, typ, val, blob.hex()))
out.close()
