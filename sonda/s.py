import urllib.request, zipfile, io, collections
u = "https://bvmf.bmfbovespa.com.br/InstDados/SerHist/COTAHIST_D01122026.ZIP"
b = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=120).read()
z = zipfile.ZipFile(io.BytesIO(b))
ls = z.open(z.namelist()[0]).read().decode("latin-1").splitlines()
c = collections.Counter()
for l in ls:
    if l[:2] != "01": continue
    tk = l[12:24].strip()
    if tk[-2:] in ("34", "35", "33", "32", "39", "31"):
        c[(l[10:12], l[24:27], l[39:42])] += 1
    if tk in ("AAPL34", "NVDC34", "GOGL34", "GOGL35", "BERK34", "TSMC34", "IVVB11"):
        print(repr(l))
print(c.most_common(20))
