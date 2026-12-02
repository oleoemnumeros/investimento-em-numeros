"""BDRs de empresas: cadastro e proventos (B3), dólar PTAX (Banco Central) e ligação com a empresa na SEC.

- Lista de BDRs da B3 (exceto BDRs de ETF) e, para as que têm liquidez, os proventos e a quantidade de BDRs emitidas.
- Empresa na SEC: tabela de correções em data/manuais/bdr_sec.json, senão pelo nome.
- Proporção (quantas BDRs equivalem a 1 ação lá fora) = BDRs emitidas (B3) ÷ ações em circulação (SEC),
  arredondada para um número redondo; se não ficar perto de um, a BDR fica sem indicadores (só cotação e proventos).

Saídas: data/bdr/bdrs.json, data/bdr/proventos.json, data/bdr/ptax.json
Uso: python scripts/bdrs.py
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import re
import statistics
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor

from comum import DADOS, baixa, grava_json, le_json, log
from proventos import emissor

PASTA = DADOS / "bdr"
LISTA = "https://sistemaswebb3-listados.b3.com.br/listedCompaniesProxy/CompanyCall/GetCompaniesBDR/{}"
SGS = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.1/dados?formato=json&dataInicial={}&dataFinal={}"
SEC_UA = {"User-Agent": "InvestimentoEmNumeros oleoemnumeros@gmail.com"}
LIQ_MIN = 200_000          # R$ por dia (mediana dos últimos 60 pregões) para ter página
HOJE = dt.date.today()


def b64(d) -> str:
    return base64.b64encode(json.dumps(d, separators=(",", ":")).encode()).decode()


# ---------------------------------------------------------------- dólar
def ptax() -> dict:
    """Dólar PTAX de venda, diário, desde 2015 (série 1 do SGS). Incremental."""
    arq = PASTA / "ptax.json"
    out = le_json(arq, {}) or {}
    ini = dt.date(2015, 1, 1)
    if out:
        ini = dt.date.fromisoformat(max(out)) - dt.timedelta(days=10)
    while ini <= HOJE:
        fim = min(dt.date(ini.year + 9, 12, 31), HOJE)
        txt = baixa(SGS.format(f"{ini:%d/%m/%Y}", f"{fim:%d/%m/%Y}"), timeout=90)
        for x in json.loads(txt):
            d = dt.datetime.strptime(x["data"], "%d/%m/%Y").date().isoformat()
            out[d] = float(x["valor"])
        ini = fim + dt.timedelta(days=1)
    grava_json(arq, dict(sorted(out.items())))
    log(f"PTAX: {len(out)} dias, último {max(out)} = {out[max(out)]}")
    return out


# ---------------------------------------------------------------- B3
def lista_b3() -> dict:
    out, pg = {}, 1
    while True:
        d = json.loads(baixa(LISTA.format(b64({"language": "pt-br", "pageNumber": pg, "pageSize": 120})), timeout=60))
        for x in d.get("results") or []:
            out[x["issuingCompany"].strip()] = x
        if pg >= int((d.get("page") or {}).get("totalPages") or 1):
            break
        pg += 1
        time.sleep(0.3)
    log(f"B3: {len(out)} emissores de BDR (todos os tipos)")
    return out


def liquidez() -> tuple[dict, dict]:
    """{código do emissor: [tickers]} e {ticker: volume mediano em R$ nos últimos 60 pregões}."""
    ativos = le_json(DADOS / "precos" / "ativos.json", {}) or {}
    series = {}
    for ano in (HOJE.year - 1, HOJE.year):
        for tk, ls in (le_json(DADOS / "precos" / f"bdr_{ano}.json.gz", {}) or {}).items():
            series.setdefault(tk, []).extend(ls)
    datas = sorted({l[0] for v in series.values() for l in v[-80:]})[-60:]
    vol, por_emissor = {}, {}
    for tk, ls in series.items():
        isin = (ativos.get(tk) or {}).get("isin", "")
        m = re.match(r"^BR([A-Z0-9]{4})BDR", isin)
        cod = m.group(1) if m else tk[:4]
        v = {l[0]: l[2] for l in ls if datas and l[0] >= datas[0]}
        if not v:
            continue
        vol[tk] = statistics.median([v.get(d, 0.0) for d in datas])
        por_emissor.setdefault(cod, []).append(tk)
    return por_emissor, vol


# ---------------------------------------------------------------- SEC
SUFIXOS = re.compile(r"\b(inc|incorporated|corp|corporation|co|company|ltd|limited|plc|sa|ag|nv|se|holdings?|group|the|class [a-z]|cl [a-z]|com|ord|adr|ads|llc|lp)\b")


def normaliza(nome: str) -> str:
    t = unicodedata.normalize("NFD", nome or "").encode("ascii", "ignore").decode().lower().replace("&", " and ")
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    t = SUFIXOS.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()


def sec_tickers() -> list:
    d = json.loads(baixa("https://www.sec.gov/files/company_tickers.json", headers=SEC_UA, timeout=60))
    return list(d.values())


def acha_sec(cod: str, nome_b3: str, sec: list, manual: dict):
    """(cik, ticker, título) da empresa na SEC, ou None."""
    if cod in manual:
        m = manual[cod]
        if isinstance(m, dict):
            m = m.get("ticker")
        if not m:
            return None
        x = next((x for x in sec if x["ticker"] == m), None)
        return (x["cik_str"], x["ticker"], x["title"]) if x else None
    alvo = normaliza(nome_b3)
    if not alvo:
        return None
    iguais = [x for x in sec if normaliza(x["title"]) == alvo]
    if iguais:
        x = min(iguais, key=lambda x: len(x["ticker"]))   # várias classes: o ticker mais curto (GOOGL antes de GOOG? tanto faz: mesmo CIK)
        return x["cik_str"], x["ticker"], x["title"]
    pal = set(alvo.split())
    melhor, nota = None, 0.0
    for x in sec:
        p2 = set(normaliza(x["title"]).split())
        if not p2:
            continue
        j = len(pal & p2) / len(pal | p2)
        if x["ticker"].replace(".", "")[:4] == cod:
            j += 0.2
        if j > nota:
            melhor, nota = x, j
    if melhor and nota >= 0.75:
        return melhor["cik_str"], melhor["ticker"], melhor["title"]
    return None


def acoes_sec(cik: int) -> tuple[str, float] | None:
    """(data, ações em circulação somando as classes) mais recente da capa dos formulários (dei)."""
    d = json.loads(baixa(f"https://data.sec.gov/api/xbrl/companyconcept/CIK{cik:010d}/dei/EntityCommonStockSharesOutstanding.json",
                         headers=SEC_UA, timeout=60))
    fatos = d.get("units", {}).get("shares", [])
    if not fatos:
        return None
    ult = max(f["end"] for f in fatos)
    acc = max((f for f in fatos if f["end"] == ult), key=lambda f: f["filed"])["accn"]
    tot = sum(f["val"] for f in fatos if f["end"] == ult and f["accn"] == acc)
    return ult, float(tot)


RAZOES = sorted({*range(1, 101), 120, 125, 150, 160, 200, 240, 250, 300, 400, 500, 1000} | {1 / k for k in (2, 3, 4, 5, 8, 10, 20, 25, 50, 100)})


def razao_redonda(bruta: float, tol: float = 0.04):
    """Número redondo mais perto (1, 2, 20, 48, 1/10…), se estiver a menos de tol."""
    r = min(RAZOES, key=lambda k: abs(bruta / k - 1))
    return r if abs(bruta / r - 1) <= tol else None


# ---------------------------------------------------------------- principal
def main() -> int:
    PASTA.mkdir(parents=True, exist_ok=True)
    ptax()
    lst = lista_b3()
    por_emissor, vol = liquidez()
    log(f"BDRs negociadas nos últimos 60 pregões: {len(vol)} tickers de {len(por_emissor)} emissores")
    liq = {}
    for cod, tks in por_emissor.items():
        x = lst.get(cod)
        if not x or x.get("typeBDR") == "DRE":
            continue
        tks = sorted(tks, key=lambda t: -vol[t])
        if vol[tks[0]] >= LIQ_MIN:
            liq[cod] = tks
    log(f"emissores com liquidez ≥ R$ {LIQ_MIN:,.0f}/dia: {len(liq)}")

    # proventos e BDRs emitidas (B3)
    prov = le_json(PASTA / "proventos.json", {}) or {}

    def um(c):
        time.sleep(0.3)
        try:
            return c, emissor(c)
        except Exception as e:  # noqa: BLE001
            return c, e
    erros = 0
    with ThreadPoolExecutor(4) as ex:
        for c, r in ex.map(um, sorted(liq)):
            if isinstance(r, Exception):
                erros += 1
                log(f"  proventos {c}: {r}")
            else:
                prov[c] = r
    grava_json(PASTA / "proventos.json", dict(sorted(prov.items())))
    log(f"proventos: {len(liq) - erros} emissores ok, {erros} erros")

    # SEC: empresa e proporção
    manual = {k: v for k, v in (le_json(DADOS / "manuais" / "bdr_sec.json", {}) or {}).items() if not k.startswith("_")}
    sec = sec_tickers()
    ant = (le_json(PASTA / "bdrs.json", {}) or {}).get("bdrs", {})
    out, sem_sec, sem_razao = {}, [], []
    for cod in sorted(liq):
        x = lst[cod]
        item = {"nome": (x.get("companyName") or "").strip(), "pregao": (x.get("tradingName") or "").strip(), "tipo": x.get("typeBDR"),
                "setor": (x.get("sector") or "").strip(), "subsetor": (x.get("subSector") or "").strip(),
                "segmento": (x.get("segment") or "").strip(), "tickers": liq[cod], "liq": round(vol[liq[cod][0]])}
        s = acha_sec(cod, item["nome"], sec, manual)
        emitidas = None
        try:
            emitidas = float(str((prov.get(cod) or {}).get("acoes_totais") or "0").replace(".", "").replace(",", "."))
        except ValueError:
            pass
        if s:
            item.update({"cik": s[0], "ticker_us": s[1], "nome_sec": s[2]})
            try:
                time.sleep(0.15)
                a = acoes_sec(s[0])
            except Exception as e:  # noqa: BLE001
                a = None
                log(f"  SEC ações {cod}: {e}")
            if a and emitidas:
                bruta = emitidas / a[1]
                r = razao_redonda(bruta)
                item.update({"acoes_sec": a[1], "acoes_sec_data": a[0], "emitidas_b3": emitidas, "razao_bruta": round(bruta, 4)})
                if r:
                    item["razao"] = r
                else:
                    velho = (ant.get(cod) or {}).get("razao")
                    sem_razao.append(f"{cod} ({bruta:.3f}{'; mantida ' + str(velho) if velho else ''})")
                    if velho:   # proporção conferida antes: mantém até a B3 atualizar a quantidade emitida
                        item["razao"] = velho
            else:
                sem_razao.append(f"{cod} (sem {'ações na SEC' if not a else 'BDRs emitidas na B3'})")
        else:
            sem_sec.append(f"{cod} {item['nome']}")
        if isinstance(manual.get(cod), dict) and manual[cod].get("razao"):   # proporção conferida à mão
            item["razao"] = manual[cod]["razao"]
        out[cod] = item
    grava_json(PASTA / "bdrs.json", {"atualizado": HOJE.isoformat(), "liq_min": LIQ_MIN, "bdrs": out})
    com = sum(1 for v in out.values() if v.get("razao") and v.get("cik"))
    log(f"BDRs com página: {len(out)}; ligadas à SEC com proporção: {com}")
    if sem_sec:
        log(f"  sem empresa na SEC ({len(sem_sec)}): " + "; ".join(sem_sec))
    if sem_razao:
        log(f"  proporção não confirmada ({len(sem_razao)}): " + "; ".join(sem_razao))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
