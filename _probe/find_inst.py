import sys, os
sys.stdout = open(r'E:\MOD\CellToSingularity-Trainer\_probe\find_inst.out.txt','w',encoding='utf-8')
sys.path.insert(0, r'C:\Users\18551\.agents\skills\il-toolkit\scripts')
import ildump as I
dll = r'D:\Program Files (x86)\Steam\steamapps\common\Cell to Singularity\CellToSingularity_Data\Managed\Assembly-CSharp.dll'
md = I.Metadata(open(dll,'rb').read())
n = md.rows['TypeDef']
types = {}
for i in range(1, n+1):
    td = md.row('TypeDef', i)
    name = md.s(td[1]); ns = md.s(td[2])
    full = (ns + '.' + name) if ns else name
    types[i] = (full, td)
# find Calculator
calc_idx = [i for i,(full,_) in types.items() if full == 'Calculator']
print('calc_idx', calc_idx)
ci = calc_idx[0]
td = types[ci][1]
print('td fields', [hex(x) for x in td[:7]])
# Extends token resolution
ext = td[3]
print('extends token', hex(ext))
# helper resolve
def tok_name(tok):
    if tok is None: return None
    table = tok >> 24
    rid = tok & 0xFFFFFF
    if table == 0x01:
        r = md.row('TypeRef', rid)
        return 'TypeRef ' + md.s(r[2]) + '::' + md.s(r[1])
    if table == 0x02:
        r = md.row('TypeDef', rid)
        return 'TypeDef ' + md.s(r[2])
    if table == 0x1B:
        r = md.row('TypeSpec', rid)
        blob = md.blobval(r[1])
        return 'TypeSpec ' + str(blob[:32])
    return hex(tok)
base_tok = md.coded_token(ext, 'TypeDefOrRef')
print('base', md.type_name_by_token(base_tok))

# scan all fields for Calculator type
for i,(full,td) in types.items():
    f0 = td[4]
    f1 = types[i+1][1][4] if i+1 <= n else md.rows['Field']+1
    for rid in range(f0, f1):
        r = md.row('Field', rid)
        fname = md.s(r[1])
        try:
            blob = md.blobval(r[2])
            t,_ = I._type_at(md, blob, 1)
        except Exception as e:
            t = '?'
        if 'Calculator' in str(t) and 'Controller' not in str(t):
            print('FIELD', full, fname, t, hex(r[0]))
        if fname in ('instance','Instance','_instance') and 'static' in str(t):
            pass
# print all static fields named instance* with their types for candidate singletons
print('--- instance fields ---')
for i,(full,td) in types.items():
    if full not in ('Calculator','LteController','LteBeyond','ItemInfo','SaveSystem','DooberStore','GameScene','EventController'):
        continue
    f0 = td[4]
    f1 = types[i+1][1][4] if i+1 <= n else md.rows['Field']+1
    for rid in range(f0, f1):
        r = md.row('Field', rid)
        fname = md.s(r[1])
        if 'instance' in fname.lower():
            print(full, fname, hex(r[0]), hex(r[0] | 0x04000000))


