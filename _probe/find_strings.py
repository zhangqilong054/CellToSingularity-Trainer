import sys

path = sys.argv[1]
outpath = sys.argv[2]
kws = [k.lower() for k in sys.argv[3:]]
data = open(path, 'rb').read()
out = {}
i = 0
n = len(data)
cur = []
while i + 1 < n:
    lo = data[i]
    hi = data[i + 1]
    ch = lo | (hi << 8)
    if 32 <= ch < 127 or ch in (9, 10, 13):
        cur.append(chr(ch))
        i += 2
    else:
        if len(cur) >= 3:
            s = ''.join(cur)
            out[s] = out.get(s, 0) + 1
        cur = []
        i += 2
hits = sorted(s for s in out if any(k in s.lower() for k in kws))
with open(outpath, 'w', encoding='utf-8') as f:
    for s in hits:
        f.write(repr(s) + '\n')
print('hits=%d out=%s' % (len(hits), outpath))
