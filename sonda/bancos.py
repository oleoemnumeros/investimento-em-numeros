import sys, io, zipfile, csv, urllib.request, json
sys.path.insert(0, "scripts")
from comum import baixa
CN = {"00.000.000/0001-91": "BB", "60.746.948/0001-12": "BBDC", "60.872.504/0001-23": "ITAU", "90.400.888/0001-42": "SANB"}
out = []
for doc, ano in (("ITR", 2026), ("ITR", 2025)):
    z = zipfile.ZipFile(io.BytesIO(baixa(f"https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/{doc}/DADOS/{doc.lower()}_cia_aberta_{ano}.zip", timeout=600)))
    for esc in ("con", "ind"):
        nome = f"{doc.lower()}_cia_aberta_DRE_{esc}_{ano}.csv"
        for r in csv.DictReader(io.TextIOWrapper(z.open(nome), encoding="latin-1"), delimiter=";"):
            if r["CNPJ_CIA"] in CN and r["ORDEM_EXERC"] == "ÚLTIMO" and r["DT_REFER"] in ("2026-09-30", "2025-09-30"):
                out.append("|".join([CN[r["CNPJ_CIA"]], esc, r["VERSAO"], r["DT_INI_EXERC"], r["DT_FIM_EXERC"], r["CD_CONTA"], r["DS_CONTA"], r["VL_CONTA"], r["ESCALA_MOEDA"]]))
open("sonda/saida.txt", "w").write("\n".join(out))
# v2
