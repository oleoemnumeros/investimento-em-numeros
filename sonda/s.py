import json, os, urllib.request, gzip, base64, re
os.makedirs("out", exist_ok=True)
H = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) investimento-em-numeros", "X-Requested-With": "XMLHttpRequest", "Accept-Encoding": "gzip"}
def get(u):
    r = urllib.request.urlopen(urllib.request.Request(u, headers=H), timeout=60); b = r.read()
    return gzip.decompress(b) if r.headers.get("Content-Encoding") == "gzip" else b
B = "https://fnet.bmfbovespa.com.br/fnet/publico/pesquisarGerenciadorDocumentosDados?d=0&s={s}&l={l}&o%5B0%5D%5BdataEntrega%5D=desc&cnpjFundo=11728688000147{extra}"
for nome, extra in [("todos", ""), ("cat14", "&idCategoriaDocumento=14"), ("cat14t41", "&idCategoriaDocumento=14&idTipoDocumento=41"), ("t41", "&idTipoDocumento=41")]:
    try:
        d = json.loads(get(B.format(s=0, l=100, extra=extra)))
        print("OK", nome, d.get("recordsTotal"), d.get("recordsFiltered"), [(x["categoriaDocumento"], x["tipoDocumento"], x["dataReferencia"], x["id"]) for x in d["data"][:4]])
        if nome == "cat14t41":
            open("out/lista.json", "w").write(json.dumps(d)[:200000])
            ids = [x["id"] for x in d["data"]]
            antigos = json.loads(get(B.format(s=max(d["recordsTotal"] - 3, 0), l=3, extra=extra)))
            print("mais antigos", [(x["dataReferencia"], x["dataEntrega"], x["id"]) for x in antigos["data"]])
            for i in ids[:1] + [x["id"] for x in antigos["data"][:1]]:
                b = get(f"https://fnet.bmfbovespa.com.br/fnet/publico/downloadDocumento?id={i}")
                try:
                    t = base64.b64decode(b).decode("utf-8", "ignore")
                except Exception:
                    t = b.decode("utf-8", "ignore")
                open(f"out/doc_{i}.xml", "w").write(t)
                print("DOC", i, t[:1500])
    except Exception as e:
        print("ERRO", nome, repr(e)[:300])
