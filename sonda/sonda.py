"""Sonda temporária 3: CNPJ dos FI-Infra listados (cadastro CVM + cota do informe diário). Apagar depois."""
import io, json, re, zipfile, csv, unicodedata
import requests
UA = {"User-Agent": "Mozilla/5.0 (investimentoemnumeros.com.br)"}
def get(u, **kw):
    r = requests.get(u, headers={**UA, **kw.pop("headers", {})}, timeout=180, **kw); return r.status_code, r.content
def rows(zc, nome):
    z = zipfile.ZipFile(io.BytesIO(zc))
    return list(csv.DictReader(io.StringIO(z.read(nome).decode("latin-1")), delimiter=";"))
def sa(t): return unicodedata.normalize("NFD", t or "").encode("ascii", "ignore").decode().upper()
alvo = json.load(open("sonda/infra.json"))
_, c = get("https://dados.cvm.gov.br/dados/FI/CAD/DADOS/registro_fundo_classe.zip")
cl = rows(c, "registro_classe.csv"); fu = {r["ID_Registro_Fundo"]: r for r in rows(c, "registro_fundo.csv")}
_, c = get("https://dados.cvm.gov.br/dados/FI/DOC/INF_DIARIO/DADOS/inf_diario_fi_202611.zip")
z = zipfile.ZipFile(io.BytesIO(c)); cota = {}
for r in csv.DictReader(io.StringIO(z.read(z.namelist()[0]).decode("latin-1")), delimiter=";"):
    cota[re.sub(r"\D", "", r["CNPJ_FUNDO_CLASSE"])] = (r["DT_COMPTC"], float(r["VL_QUOTA"] or 0), float(r["VL_PATRIM_LIQ"] or 0), r["NR_COTST"])
cand = []
for r in cl:
    n = sa(r["Denominacao_Social"])
    if r["Situacao"] != "Em Funcionamento Normal" or r["Forma_Condominio"] != "Fechado":
        continue
    if not re.search(r"INFRA|INCENTIV|\bIE\b|12\.?431|DEBENT", n):
        continue
    f = fu.get(r["ID_Registro_Fundo"]) or {}
    cand.append({"cnpj": re.sub(r"\D", "", r["CNPJ_Classe"]), "nome": r["Denominacao_Social"], "gestor": f.get("Gestor", ""), "cnpj_fundo": re.sub(r"\D", "", f.get("CNPJ_Fundo", "")),
                 "cota": cota.get(re.sub(r"\D", "", r["CNPJ_Classe"]))})
print("candidatos fechados de infra:", len(cand))
PAL = {"SPARTA": "SPARTA", "KINEA": "KINEA", "ITAU": "ITAU", "BTG": "BTG", "XP": "XP", "CAP": "CAPITANIA", "CAPINFR": "CAPITANIA", "BRAD": "BRADESCO", "NU": "NU ", "SUNO": "SUNO",
       "AZQ": "AZ QUEST", "RB": "RIO BRAVO", "INTER": "INTER", "BCNA": "BANCO", "VANG": "VANGUARDA", "JMBI": "JIVE", "DBIN": "DAYCOVAL", "BISE": "BRADESCO", "BCDI": "BTG", "VINF": "VINCI", "SUIN": "SUL", "OGIN": "NIKOS", "INFB": "", "RIF": "RIO", "BODI": "BOD", "CPDI": "CAPITANIA"}
for tk, (nome, preco) in alvo.items():
    toks = [t for t in re.split(r"\W+", sa(nome)) if len(t) >= 2 and t not in ("FI", "FIC", "INFRA", "INFR", "IE", "ES")]
    def nota(x):
        txt = sa(x["nome"] + " " + x["gestor"])
        s = sum(2 for t in toks if t in txt) + sum(1 for t in toks if PAL.get(t) and PAL[t].strip() and PAL[t] in txt)
        if tk[:4] in txt: s += 3
        q = x["cota"][1] if x["cota"] else 0
        r = preco / q if q else 0
        s += 3 if 0.75 <= r <= 1.25 else (1 if 0.5 <= r <= 2 else -2)
        return s, r
    best = sorted(cand, key=lambda x: -nota(x)[0])[:4]
    print(f"\n{tk} '{nome}' preço {preco}")
    for x in best:
        s, r = nota(x)
        print(f"   {s:>3} {x['cnpj']} P/VP {r:.2f} cot {x['cota'][3] if x['cota'] else '-'} | {x['nome'][:80]} | {x['gestor'][:35]} | fundo {x['cnpj_fundo']}")
print("\n=== Fundos.NET KNCA11 (41745701000137)")
s, c = get("https://fnet.bmfbovespa.com.br/fnet/publico/pesquisarGerenciadorDocumentosDados?d=0&s=0&l=5&o%5B0%5D%5BdataEntrega%5D=desc&cnpjFundo=41745701000137", headers={"X-Requested-With": "XMLHttpRequest"})
print(s, c[:900])
s, c = get("https://fnet.bmfbovespa.com.br/fnet/publico/pesquisarGerenciadorDocumentosDados?d=0&s=0&l=5&o%5B0%5D%5BdataEntrega%5D=desc&cnpjFundo=41745701000137&idCategoriaDocumento=14&idTipoDocumento=41", headers={"X-Requested-With": "XMLHttpRequest"})
print("avisos", s, c[:400])
