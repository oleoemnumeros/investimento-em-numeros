import sys, io, zipfile, csv, json
sys.path.insert(0, "scripts")
from comum import baixa, CVM
out = []
txt = baixa(f"{CVM}/CAD/DADOS/cad_cia_aberta.csv").decode("latin-1")
alvo = ("BTG PACTUAL", "C&A MODAS", "CSN MINERA", "MBRF", "MARFRIG", "SIDERURGICA NACIONAL", "SIDERÚRGICA NACIONAL")
cnpjs = {}
for r in csv.DictReader(io.StringIO(txt), delimiter=";"):
    n = (r["DENOM_SOCIAL"] + " " + r["DENOM_COMERC"]).upper()
    if any(a in n for a in alvo):
        out.append("CAD " + json.dumps({k: r[k] for k in ("CNPJ_CIA", "DENOM_SOCIAL", "SIT", "SIT_EMISSOR", "CD_CVM")}, ensure_ascii=False))
        cnpjs[r["CNPJ_CIA"]] = r["DENOM_SOCIAL"]
for ano in (2026, 2025):
    z = zipfile.ZipFile(io.BytesIO(baixa(f"{CVM}/DOC/FCA/DADOS/fca_cia_aberta_{ano}.zip", timeout=600)))
    nome = f"fca_cia_aberta_valor_mobiliario_{ano}.csv"
    for r in csv.DictReader(io.TextIOWrapper(z.open(nome), encoding="latin-1"), delimiter=";"):
        if r["CNPJ_Companhia"] in cnpjs:
            out.append(f"FCA{ano} " + json.dumps({k: r.get(k) for k in ("CNPJ_Companhia", "Data_Referencia", "Versao", "Valor_Mobiliario", "Codigo_Negociacao", "Mercado", "Data_Fim_Negociacao", "Segmento")}, ensure_ascii=False))
open("sonda/saida.txt", "w").write("\n".join(out))
