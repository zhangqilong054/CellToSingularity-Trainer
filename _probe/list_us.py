import sys
sys.path.insert(0, r'C:\Users\18551\.agents\skills\il-toolkit\scripts')
import ildump as I
md = I.Metadata(open(sys.argv[1],'rb').read())
out = open(sys.argv[2],'w',encoding='utf-8')
base, size = md.streams.get('#US',(0,0))
p = base + 1
end = base + size
seen = set()
while p < end:
    b0 = md.data[p]
    if b0 == 0:
        p += 1; continue
    try:
        if b0 & 0x80 == 0: ln = b0; hp = 1
        elif b0 & 0xC0 == 0x80: ln = ((b0 & 0x3F) << 8) | md.data[p+1]; hp = 2
        else: ln = ((b0 & 0x1F) << 24) | (md.data[p+1] << 16) | (md.data[p+2] << 8) | md.data[p+3]; hp = 4
    except Exception:
        break
    raw = md.data[p+hp:p+hp+ln-1]
    s = raw.decode('utf-16-le','replace')
    p = p + hp + ln
    if s not in seen:
        seen.add(s)
        out.write(repr(s)+'\n')
out.close()
print('strings', len(seen))
