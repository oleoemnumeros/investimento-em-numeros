"""Debêntures: cadastro, taxas indicativas da ANBIMA, negócios do mercado secundário e agenda de pagamentos.

Fontes públicas, baixadas por download direto:
- ANBIMA, Mercado Secundário de Debêntures (arquivo diário db AAMMDD.txt): taxa indicativa, PU, % do par, duration e a NTN-B
  de referência de ~1.300 debêntures. A ANBIMA só deixa os últimos 5 dias úteis no ar, então o robô guarda o histórico.
- SND (debentures.com.br, da ANBIMA): características de todas as debêntures registradas (emissor, CNPJ, indexador,
  vencimento, garantia, juros, amortização, incentivada pela Lei 12.431), negócios do mercado secundário por dia
  (quantidade, nº de negócios, PU médio, % do PU da curva) e agenda de eventos (juros, amortização, vencimento).
- CVM (ofertas da Resolução 160): público-alvo, incentivo fiscal e agência de rating de cada emissão, casados por CNPJ e
  número da emissão.
Saídas em data/debentures/: anbima/AAAA-MM-DD.json.gz, negocios/AAAA-MM.json.gz, cadastro.json.gz, agenda.json
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import re
import zipfile

from comum import DADOS, baixa, grava_json, le_json, log

PASTA = DADOS / "debentures"
HOJE = dt.date.today()
ANB = "https://www.anbima.com.br/informacoes/merc-sec-debentures/arqs/db{:%y%m%d}.txt"
SND = "https://www.debentures.com.br/exploreosnd/consultaadados/"
CARAC = SND + "emissoesdedebentures/caracteristicas_e.asp?tip_deb=publicas&op_exc=Nada"
# atenção: a consulta de negócios lê as datas como mês/dia/ano; a agenda, como dia/mês/ano
NEG = SND + "mercadosecundario/precosdenegociacao_e.asp?op_exc=False&emissor=&isin=&ativo=&dt_ini={:%m/%d/%Y}&dt_fim={:%m/%d/%Y}"
AGE = SND + "eventosfinanceiros/agenda_e.asp?op_exc=False&emissor=&ativo=&evento=&dt_ini={:%d/%m/%Y}&dt_fim={:%d/%m/%Y}"
CVM160 = "https://dados.cvm.gov.br/dados/OFERTA/DISTRIB/DADOS/oferta_distribuicao.zip"
ANOS_NEG = 3


def n(v):
    v = (v or "").strip()
    if v in ("", "--", "-", "N/D"):
        return None
    try:
        return float(v.replace(".", "").replace(",", ".")) if "," in v else float(v)
    except ValueError:
        return None


def iso(d):
    d = (d or "").strip()
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", d)
    return f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}" if m else None


def indexador(txt: str):
    """'DI + 1,6%' -> ('DI+', 1.6); '106,99% do DI' -> ('%DI', 106.99); 'IPCA + 7,4%' -> ('IPCA', 7.4); 'PREFIXADO 12,5%' -> ('PRE', 12.5)."""
    t = (txt or "").upper().replace(" ", "")
    v = n((re.search(r"(-?[\d.,]+)%", t) or [None, ""])[1])
    if t.startswith("DI+"):
        return "DI+", v
    if "DODI" in t or t.endswith("DI"):
        return "%DI", v
    if t.startswith("IPCA"):
        return "IPCA", v
    if t.startswith("IGP"):
        return "IGPM", v
    if t.startswith("PRE"):
        return "PRE", v
    return "OUTRO", v


# ---------------------------------------------------------------- ANBIMA
def anbima_dia(d: dt.date):
    try:
        txt = baixa(ANB.format(d), tentativas=2, timeout=60).decode("latin-1")
    except FileNotFoundError:
        return None
    out = {}
    for linha in txt.splitlines():
        f = linha.split("@")
        if len(f) != 15 or f[0].strip() in ("", "Código"):
            continue
        cod = f[0].strip()
        idx, tx_em = indexador(f[3])
        out[cod] = {"nome": re.sub(r"\s*\(\*+\)", "", f[1]).strip(), "venc": iso(f[2]), "idx": idx, "txe": tx_em, "idx_txt": f[3].strip(),
                    "txc": n(f[4]), "txv": n(f[5]), "txi": n(f[6]), "dp": n(f[7]), "imin": n(f[8]), "imax": n(f[9]),
                    "pu": n(f[10]), "par": n(f[11]), "dur": n(f[12]), "reune": n(f[13]), "ntnb": iso(f[14])}
    return out


def atualizar_taxas():
    """Um arquivo por dia em data/debentures/anbima/ (nunca reescrito: o histórico cresce sem pesar no git)."""
    pasta = PASTA / "anbima"
    pasta.mkdir(parents=True, exist_ok=True)
    novos = 0
    for k in range(10, -1, -1):
        dia = HOJE - dt.timedelta(days=k)
        arq = pasta / f"{dia.isoformat()}.json.gz"
        if dia.weekday() >= 5 or arq.exists():
            continue
        x = anbima_dia(dia)
        if x:
            grava_json(arq, x, gz=True)
            novos += 1
    dias = sorted(pasta.glob("*.json.gz"))
    if not dias:
        raise RuntimeError("ANBIMA: nenhum arquivo dos últimos dias")
    hoje = le_json(dias[-1], {})
    log(f"ANBIMA: {len(hoje)} debêntures precificadas em {dias[-1].name[:10]}; {novos} dia(s) novo(s); histórico desde {dias[0].name[:10]}")
    return hoje


# ---------------------------------------------------------------- SND
def tabela_snd(txt: str, marca: str):
    linhas = txt.splitlines()
    i = next(k for k, l in enumerate(linhas) if l.startswith(marca))
    cab = [c.strip() for c in linhas[i].split("\t")]
    for l in linhas[i + 1:]:
        if l.strip():
            yield cab, [c.strip() for c in l.split("\t")]


def cadastro_snd():
    txt = baixa(CARAC, timeout=600).decode("latin-1")
    out = {}
    for cab, r in tabela_snd(txt, "Codigo do Ativo"):
        if len(r) < len(cab) - 3:
            continue
        x = dict(zip(cab, r))
        if x.get("Situacao") != "Registrado":
            continue
        g = lambda k: x.get(k, "")  # noqa: E731
        q = lambda k: int(n(g(k)) or 0)  # noqa: E731
        cada = lambda k, u: (f"{int(g(k))} {g(u).lower()}" if g(k).strip("0") and g(u) else "")  # noqa: E731
        out[g("Codigo do Ativo")] = {
            "emp": re.sub(r"\s+", " ", g("Empresa")), "cnpj": re.sub(r"\D", "", g("CNPJ")), "isin": g("ISIN"), "serie": g("Serie"),
            "emissao": g("Emissao").lstrip("0"), "dt_emis": iso(g("Data de Emissao")), "venc": iso(g("Data de Vencimento")),
            "ini_rent": iso(g("Data do Inicio da Rentabilidade")), "reg": g("Registro CVM da Emissao"),
            "garantia": g("Garantia/Especie"), "classe": g("Classe"), "q_emit": q("Quantidade Emitida"), "q_merc": q("Quantidade em Mercado"),
            "vne": n(g("Valor Nominal na Emissao")), "vna": n(g("Valor Nominal Atual")), "dt_vna": iso(g("Data Ult. VNA")),
            "indice": g("indice"), "pct": n(g("Percentual Multiplicador/Rentabilidade")), "juros": n(g("Juros Criterio Novo - Taxa")),
            "juros_cada": cada("Juros Criterio Novo - Cada", "Juros Criterio Novo - Unidade"), "juros_car": iso(g("Juros Criterio Novo - Carencia")),
            "amort_cada": cada("Amortizacao - Cada", "Amortizacao - Unidade"), "amort_car": iso(g("Amortizacao - Carencia")),
            "amort_tipo": g("Tipo de Amortizacao"), "coord": g("Coordenador Lider"), "agente": g("Agente Fiduciario"),
            "mandatario": g("Banco Mandatario"), "incent": {"S": True, "N": False}.get(g("Deb. Incent. (Lei 12.431)")),
            "resgate": {"S": True, "N": False}.get(g("Resgate Antecipado")), "conv": "Convers" in g("Classe"),
        }
    log(f"SND: {len(out)} debêntures registradas")
    return out


def negocios_snd():
    """Um arquivo por mês em data/debentures/negocios/ ({código: [[data, quantidade, negócios, PU médio, % PU da curva]]})."""
    pasta = PASTA / "negocios"
    pasta.mkdir(parents=True, exist_ok=True)
    meses = sorted(pasta.glob("*.json.gz"))
    if meses:
        ult = max((s[-1][0] for s in (le_json(meses[-1], {}) or {}).values() if s), default=meses[-1].name[:7] + "-01")
        ini = dt.date.fromisoformat(ult) - dt.timedelta(days=7)
    else:
        ini = HOJE - dt.timedelta(days=365)
    cache, novos = {}, 0
    a = ini
    while a <= HOJE:
        b = min(a + dt.timedelta(days=20), HOJE)
        try:
            txt = baixa(NEG.format(a, b), timeout=300).decode("latin-1")
        except Exception as e:  # noqa: BLE001
            log(f"  negócios {a}..{b}: {e}")
            a = b + dt.timedelta(days=1)
            continue
        for cab, r in tabela_snd(txt, "Data\t"):
            x = dict(zip(cab, r))
            d, cod = iso(x.get("Data")), x.get("Código do Ativo", "").strip()
            if not d or not cod or not (a.isoformat() <= d <= b.isoformat()):
                continue
            mes = d[:7]
            if mes not in cache:
                cache[mes] = le_json(pasta / f"{mes}.json.gz", {}) or {}
            s = cache[mes].setdefault(cod, [])
            s[:] = [p for p in s if p[0] != d]
            s.append([d, int(n(x.get("Quantidade")) or 0), int(n(x.get("Número de Negócios")) or 0), n(x.get("PU Médio")), n(x.get("% PU da Curva"))])
            s.sort()
            novos += 1
        a = b + dt.timedelta(days=1)
    for mes, h in cache.items():
        grava_json(pasta / f"{mes}.json.gz", dict(sorted(h.items())), gz=True)
    corte = (HOJE - dt.timedelta(days=365 * ANOS_NEG)).isoformat()[:7]
    for f in pasta.glob("*.json.gz"):
        if f.name[:7] < corte:
            f.unlink()
    log(f"SND negócios: {novos} linhas desde {ini} ({len(cache)} mês(es) gravado(s))")


def agenda_snd():
    txt = baixa(AGE.format(HOJE - dt.timedelta(days=10), HOJE + dt.timedelta(days=200)), timeout=300).decode("latin-1")
    ev = []
    for cab, r in tabela_snd(txt, "Data do Evento"):
        x = dict(zip(cab, r))
        if not iso(x.get("Data do Evento")):
            continue
        ev.append([iso(x["Data do Evento"]), iso(x.get("Data do Pagamento")) or iso(x["Data do Evento"]), x.get("Ativo", "").strip(),
                   x.get("Evento", "").strip(), n(x.get("Taxa/Percentual"))])
    ev.sort()
    grava_json(PASTA / "agenda.json", ev)
    log(f"SND agenda: {len(ev)} eventos")


# ---------------------------------------------------------------- CVM
def ofertas_cvm():
    """{(cnpj, emissão): {publico, incent, rating}} das ofertas de debêntures da Resolução 160."""
    z = zipfile.ZipFile(io.BytesIO(baixa(CVM160, timeout=600)))
    nome = next(x for x in z.namelist() if "160" in x)
    out = {}
    for r in csv.DictReader(io.TextIOWrapper(z.open(nome), encoding="latin-1", newline=""), delimiter=";"):
        if r.get("Valor_Mobiliario") != "Debêntures" or r.get("Status_Requerimento") in ("Oferta Revogada", "Registro Caducado"):
            continue
        k = (re.sub(r"\D", "", r.get("CNPJ_Emissor", "")), (r.get("Emissao") or "").strip().lstrip("0"))
        rating = (r.get("Avaliador_Risco") or "").strip()
        out[f"{k[0]}|{k[1]}"] = {"publico": r.get("Publico_alvo") or None, "incent": {"S": True, "N": False}.get(r.get("Titulo_incentivado")),
                                 "rating": None if rating.lower() in ("", "n/a", "na", "não há", "nao ha") else rating[:60],
                                 "data": r.get("Data_Registro") or r.get("Data_requerimento"), "valor": r.get("Valor_Total_Registrado")}
    log(f"CVM: {len(out)} ofertas de debêntures (Resolução 160)")
    return out


def main() -> int:
    PASTA.mkdir(parents=True, exist_ok=True)
    hoje = atualizar_taxas()
    try:
        cad = cadastro_snd()
    except Exception as e:  # noqa: BLE001
        log(f"SND cadastro: {e}; mantendo o anterior")
        cad = (le_json(PASTA / "cadastro.json.gz", {}) or {}).get("cad", {})
    try:
        cvm = ofertas_cvm()
    except Exception as e:  # noqa: BLE001
        log(f"CVM: {e}")
        cvm = {}
    for cod, c in cad.items():
        o = cvm.get(f"{c['cnpj']}|{c['emissao']}")
        if o:
            c["publico"], c["rating"] = o["publico"], o["rating"]
            if c.get("incent") is None:
                c["incent"] = o["incent"]
    sem = [k for k in hoje if k not in cad]
    grava_json(PASTA / "cadastro.json.gz", {"atualizado": HOJE.isoformat(), "cad": cad}, gz=True)
    log(f"Cadastro: {len(cad)} registradas; {sum(1 for c in cad.values() if c.get('publico'))} com público-alvo da CVM; "
        f"{len(sem)} precificadas pela ANBIMA sem cadastro no SND ({', '.join(sem[:10])})")
    for f in (negocios_snd, agenda_snd):
        try:
            f()
        except Exception as e:  # noqa: BLE001
            log(f"{f.__name__}: {e}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
