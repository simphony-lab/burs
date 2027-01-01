# usage: smali_str.py MainActivity.smali page.html extract|inject
import re,sys
f,page,mode=sys.argv[1:4]; s=open(f,encoding='utf-8').read()
m=re.search(r'const-string(?:/jumbo)? v2, "(<!DOCTYPE(?:[^"\\]|\\.)*)"',s); assert m
if mode=='extract':
    v=m.group(1); out=[];i=0
    simple={'n':'\n','t':'\t','r':'\r','"':'"',"'":"'",'\\':'\\','b':'\b','f':'\f'}
    for x in re.finditer(r'\\u([0-9a-fA-F]{4})|\\(.)|([^\\]+)',v,re.S):
        out.append(chr(int(x.group(1),16)) if x.group(1) else simple[x.group(2)] if x.group(2) else x.group(3))
    open(page,'w',encoding='utf-8',newline='').write(''.join(out).encode('utf-16','surrogatepass').decode('utf-16'))
else:
    o=[]
    for c in open(page,encoding='utf-8',newline='').read():
        n=ord(c)
        if c=='\\': o.append('\\\\')
        elif c=='"': o.append('\\"')
        elif c=='\n': o.append('\\n')
        elif c=='\t': o.append('\\t')
        elif c=='\r': o.append('\\r')
        elif 32<=n<127: o.append(c)
        elif n>0xffff: n-=0x10000; o.append('\\u%04x\\u%04x'%(0xd800+(n>>10),0xdc00+(n&1023)))
        else: o.append('\\u%04x'%n)
    open(f,'w',encoding='utf-8').write(s[:m.start(1)]+''.join(o)+s[m.end(1):])
