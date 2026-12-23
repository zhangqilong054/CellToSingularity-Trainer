import re, sys
d = open(sys.argv[1],'rb').read()
out = open(sys.argv[2],'w',encoding='utf-8')
for m in re.finditer(rb'[ -~]{4,}', d):
    s = m.group().decode('latin-1')
    out.write('%d %s\n' % (m.start(), s))
out.close()
print(len(d))
