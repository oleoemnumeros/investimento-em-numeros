import sys, io, zipfile, csv, json
sys.path.insert(0, "scripts")
from comum import baixa, CVM
out = []
z = zipfile.ZipFile(io.BytesIO(baixa(f"{CVM}/DOC/FCA/DADOS/fca_cia_aberta_2026.zip", timeout=600)))
out.append("ARQUIVOS FCA: " + ", ".join(z.namelist()))
nome = [n for n in z.namelist() if "geral" in n][0]
rows = list(csv.DictReader(io.TextIOWrapper(z.open(nome), encoding="latin-1"), delimiter=";"))
out.append("COLUNAS GERAL: " + ", ".join(rows[0].keys()))
alvo = ("WEG", "VALE", "ITAU UNIBANCO HOLDING", "PETROLEO BRASILEIRO", "LOCALIZA", "SUZANO", "MAGAZINE", "BRAVA", "TOTVS", "RAIA")
for r in rows:
    n = r.get("Nome_Empresarial", "").upper()
    if any(a in n for a in alvo):
        out.append(json.dumps({k: v for k, v in r.items() if k in ("Nome_Empresarial", "Setor_Atividade", "Descricao_Atividade", "Pais_Origem", "Data_Constituicao")}, ensure_ascii=False))
try:
    z2 = zipfile.ZipFile(io.BytesIO(baixa(f"{CVM}/DOC/FRE/DADOS/fre_cia_aberta_2026.zip", timeout=900)))
    out.append("ARQUIVOS FRE: " + ", ".join(z2.namelist()))
except Exception as e:
    out.append(f"FRE erro {e}")
open("sonda/saida.txt", "w").write("\n".join(out))
