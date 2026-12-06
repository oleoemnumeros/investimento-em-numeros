"""Sonda temporária: ofertas da CVM (debêntures)."""
import io, zipfile, csv, collections, requests
r = requests.get("https://dados.cvm.gov.br/dados/OFERTA/DISTRIB/DADOS/oferta_distribuicao.zip", timeout=300)
z = zipfile.ZipFile(io.BytesIO(r.content))
for n in z.namelist():
    print("==", n, z.getinfo(n).file_size)
    t = z.read(n).decode("latin-1")
    rows = list(csv.DictReader(io.StringIO(t), delimiter=";"))
    print(list(rows[0].keys()))
    deb = [x for x in rows if "ebênt" in " ".join(str(v) for v in x.values())[:2000]]
    print("deb", len(deb))
    for k in rows[0].keys():
        c = collections.Counter(x.get(k) for x in deb)
        print("  ", k, "|", len(c), "|", [str(a)[:60] for a, _ in c.most_common(5)])
    for x in deb[-3:]:
        print({k: v for k, v in x.items() if v})
