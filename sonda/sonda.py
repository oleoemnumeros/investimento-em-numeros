"""Sonda temporária 5: roda a coleta de Fiagro e FI-Infra, baixa proventos e guarda tudo num ramo à parte. Apagar depois."""
import json, sys, time
sys.path.insert(0, "scripts")
import fiagro_infra, fiis
from comum import grava_json
d = fiagro_infra.coletar(20_000)
grava_json(fiagro_infra.PASTA / "sonda_outros.json.gz", d, gz=True)
prov = {}
for f in d.values():
    cod = f["tickers"][0][:4]
    try:
        prov[cod] = fiis.proventos_fundo(cod)
    except Exception as e:
        print("prov", cod, e)
    time.sleep(0.25)
grava_json(fiagro_infra.PASTA / "sonda_prov.json", prov)
docs = {}
for c in d:
    try:
        docs[c] = fiis.documentos(c)
    except Exception as e:
        print("docs", c, e)
    time.sleep(0.2)
grava_json(fiagro_infra.PASTA / "sonda_docs.json", docs)
print("ok", len(d), len(prov), sum(1 for v in docs.values() if v))
