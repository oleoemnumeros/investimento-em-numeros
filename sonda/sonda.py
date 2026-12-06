"""Sonda temporária: API do ANBIMA Data."""
import os, re, requests
os.makedirs("out", exist_ok=True)
S = requests.Session(); S.headers["User-Agent"] = "Mozilla/5.0 (investimentoemnumeros.com.br)"
base = "https://data.anbima.com.br"
r = S.get(base + "/debentures/AEGP19/caracteristicas", timeout=60)
html = r.text
print("page", r.status_code, len(html))
print("env:", S.get(base + "/env-config.js", timeout=60).text[:3000])
srcs = re.findall(r'src="([^"]+\.js)"', html)
achados = set()
for s in srcs:
    js = S.get(base + s if s.startswith("/") else s, timeout=60).text
    for m in re.findall(r'["\'`](https?://[^"\'`\s]{5,120}|/(?:api|web-bff|bff)[^"\'`\s]{0,120})["\'`]', js):
        achados.add(m)
    for m in re.findall(r'.{60}debentures.{80}', js)[:15]:
        achados.add("CTX " + m)
for a in sorted(achados):
    print(a[:300])
# chunks de páginas listados no buildManifest
bm = re.findall(r'/_next/static/[^"]+/_buildManifest\.js', html)
print("bm", bm)
if bm:
    t = S.get(base + bm[0], timeout=60).text
    pgs = sorted(set(re.findall(r'static/chunks/pages/[^"]*debentur[^"]*\.js', t)))
    print(pgs)
    for p in pgs[:6]:
        js = S.get(base + "/_next/" + p, timeout=60).text
        for m in sorted(set(re.findall(r'["\'`]([^"\'`]{0,60}(?:api|bff|v1|v2)[^"\'`]{0,100})["\'`]', js)))[:60]:
            print("  ", p[-40:], m[:200])
