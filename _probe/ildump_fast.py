#!/usr/bin/env python3
"""Fast filtered IL dump: precomputes method/field owner maps to avoid the
O(methods*types) scans in the stock ildump.py main loop."""
import sys, struct
sys.path.insert(0, r'C:\Users\18551\.agents\skills\il-toolkit\scripts')
import ildump as I

def build_maps(md):
    ntypes = md.rows.get('TypeDef', 0)
    tds = [md.row('TypeDef', i) for i in range(1, ntypes + 1)]
    method_owner = {}
    field_owner = {}
    for i, td in enumerate(tds):
        tname = md.full_typename(md.s(td[2]), md.s(td[1]))
        nm = tds[i + 1][5] if i + 1 < len(tds) else md.rows.get('MethodDef', 0) + 1
        nf = tds[i + 1][4] if i + 1 < len(tds) else md.rows.get('Field', 0) + 1
        for rid in range(td[5], nm):
            method_owner[rid] = tname
        for rid in range(td[4], nf):
            field_owner[rid] = tname
    return method_owner, field_owner

def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    opts = {}
    for i, a in enumerate(sys.argv):
        if a.startswith('--'):
            opts[a[2:]] = sys.argv[i + 1] if i + 1 < len(sys.argv) else ''
    if not args:
        raise SystemExit('usage: ildump_fast.py dll [--filter SUBSTR] [--type SUBSTR] [--out FILE]')
    data = open(args[0], 'rb').read()
    md = I.Metadata(data)
    method_owner, field_owner = build_maps(md)
    def fast_type_of_method(rid):
        return method_owner.get(rid, '?')
    def fast_field_name(tok):
        t = tok >> 24
        rid = tok & 0xFFFFFF
        if t == 0x04:
            r = md.row('Field', rid)
            return '%s::%s' % (field_owner.get(rid, '?'), md.s(r[1]))
        return orig_field_name(tok)
    orig_field_name = md.field_name
    md.type_of_method = fast_type_of_method
    md.field_name = fast_field_name
    tfilter = opts.get('type', '').lower()
    mfilter = opts.get('filter', '').lower()
    out = []
    out.append('# %s  version=%s  rows=%s' % (args[0], md.version, md.rows))
    n = md.rows.get('MethodDef', 0)
    for rid in range(1, n + 1):
        r = md.row('MethodDef', rid)
        mname = md.s(r[3])
        if mfilter and mfilter not in mname.lower():
            continue
        tname = method_owner.get(rid, '?')
        if tfilter and tfilter not in tname.lower():
            continue
        body = I.method_body(md, rid)
        if body[2] is None:
            out.append('\n// %s::%s  0x%06x  %s\n//   <no body>' % (
                tname, mname, 0x06000000 | rid, I.sig_text(md, body[1])))
            continue
        maxstack, local_tok, code_off, code = body[2]
        out.append('\n// %s::%s  0x%06x  %s' % (
            tname, mname, 0x06000000 | rid, I.sig_text(md, body[1])))
        out.append('//   maxstack=%d locals=0x%08x codesize=%d' % (
            maxstack, local_tok, len(code)))
        out.extend(I.disasm(md, code, code_off))
    text = '\n'.join(out)
    if 'out' in opts:
        open(opts['out'], 'w', encoding='utf-8').write(text)
        print('wrote %s (%d bytes)' % (opts['out'], len(text)))
    else:
        print(text)

if __name__ == '__main__':
    main()
