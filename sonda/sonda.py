"""Sonda temporária 4: roda a coleta de Fiagro e FI-Infra e guarda o resultado. Apagar depois."""
import json, sys
sys.path.insert(0, "scripts")
import fiagro_infra
from comum import grava_json
d = fiagro_infra.coletar(20_000)
grava_json(fiagro_infra.PASTA / "sonda_outros.json.gz", d, gz=True)
for c, f in sorted(d.items(), key=lambda kv: (kv[1]["classe"], kv[1]["tickers"][0])):
    m = f["mensal"]; ult = m[max(m)] if m else None
    print(f["classe"], f["tickers"], c, f["nome"][:60], "|", f["segmento"], "| meses", len(m), "| ult", dict(zip(f["colunas"], ult)) if ult else None)
