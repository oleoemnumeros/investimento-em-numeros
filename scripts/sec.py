"""Balanços trimestrais das empresas das BDRs, pela base XBRL pública da SEC (companyfacts).

Mesmo formato de data/balancos.json.gz (CVM), em dólares:
{"BDR:<código B3>": {"fin": bool, "q": {fim: {receita, bruto, ebit, da, lucro, lucro_ctrl}},
                      "bal": {fim: {ativo, caixa, divida, pl, pl_ctrl}}, "acoes": {data: {"on": ações}}, "moeda": "USD", ...}}
- Trimestres: o valor de 3 meses quando a empresa informa; senão, a diferença entre acumulados (ex.: ano − 9 meses).
- Ações: capa dos formulários (todas as classes), corrigidas por desdobramentos e grupamentos para a base de hoje.
Só entra quem informa em dólar (10-Q/10-K e 20-F em US$). Uso: python scripts/sec.py
"""
from __future__ import annotations

import datetime as dt
import json
import time
from concurrent.futures import ThreadPoolExecutor

from comum import DADOS, baixa, grava_json, le_json, log

SEC_UA = {"User-Agent": "InvestimentoEmNumeros oleoemnumeros@gmail.com"}
URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{:010d}.json"
DESDE = "2013-01-01"

# ordem de preferência; para cada período vale o primeiro conceito que tiver o número
DUR = {
    "receita": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "RevenueFromContractWithCustomerIncludingAssessedTax",
                "SalesRevenueNet", "SalesRevenueGoodsNet", "RevenuesNetOfInterestExpense", "Revenue"],
    "bruto": ["GrossProfit"],
    "ebit": ["OperatingIncomeLoss", "ProfitLossFromOperatingActivities"],
    "da": ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization", "DepreciationAmortizationAndAccretionNet",
           "DepreciationAmortizationAndOther", "DepreciationAndAmortisationExpense"],
    "lucro_ctrl": ["NetIncomeLoss", "ProfitLossAttributableToOwnersOfParent"],
    "lucro": ["ProfitLoss", "NetIncomeLoss", "ProfitLossAttributableToOwnersOfParent"],
}
INST = {
    "ativo": ["Assets"],
    "pl_ctrl": ["StockholdersEquity", "EquityAttributableToOwnersOfParent"],
    "pl": ["StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest", "Equity", "StockholdersEquity"],
    "_caixa": ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", "CashAndCashEquivalents", "Cash"],
    "_aplic": ["ShortTermInvestments", "MarketableSecuritiesCurrent", "AvailableForSaleSecuritiesDebtSecuritiesCurrent", "CurrentFinancialAssetsAtFairValueThroughProfitOrLoss"],
    "_ltd": ["LongTermDebt", "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities"],
    "_ltd_nc": ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations", "NoncurrentPortionOfNoncurrentBorrowings"],
    "_ltd_c": ["LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent", "CurrentPortionOfNoncurrentBorrowings"],
    "_curta": ["ShortTermBorrowings", "CommercialPaper", "ShorttermBorrowings"],
    "_div_ifrs": ["Borrowings"],
}


def _dias(a: str, b: str) -> int:
    return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days


def fatos(facts: dict, conceitos: list, instant: bool):
    """{(início, fim) ou fim: valor} juntando os conceitos na ordem de preferência (último arquivamento vence)."""
    out = {}
    for c in conceitos:
        for tax in ("us-gaap", "ifrs-full"):
            u = ((facts.get(tax) or {}).get(c) or {}).get("units", {}).get("USD")
            if not u:
                continue
            este = {}
            for f in u:
                if f.get("end", "") < DESDE or f.get("form", "") not in ("10-Q", "10-K", "20-F", "40-F", "10-Q/A", "10-K/A", "20-F/A", "6-K"):
                    continue
                if instant:
                    if "start" in f:
                        continue
                    k = f["end"]
                else:
                    if "start" not in f:
                        continue
                    k = (f["start"], f["end"])
                if k not in este or f["filed"] > este[k][1]:
                    este[k] = (f["val"], f["filed"])
            for k, (v, _) in este.items():
                out.setdefault(k, float(v))
    return out


def trimestres(dur: dict) -> dict:
    """{fim do trimestre: valor de 3 meses}, direto ou por diferença de acumulados com o mesmo início."""
    q = {}
    for (a, b), v in dur.items():
        if 80 <= _dias(a, b) <= 100:
            q[b] = v
    por_ini = {}
    for (a, b), v in dur.items():
        if _dias(a, b) <= 380:
            por_ini.setdefault(a, {})[b] = v
    for a, fins in por_ini.items():
        ords = sorted(fins)
        for i, b in enumerate(ords):
            if b in q or _dias(a, b) < 150:
                continue
            ant = [x for x in ords[:i] if 80 <= _dias(x, b) <= 100]
            if ant:
                q[b] = fins[b] - fins[ant[-1]]
                continue
            # ano inteiro sem o acumulado de 9 meses: ano − os três trimestres anteriores
            if 350 <= _dias(a, b) <= 380:
                tri = sorted(f for f in q if a < f < b)
                if len(tri) == 3 and 80 <= _dias(tri[-1], b) <= 100:
                    q[b] = fins[b] - sum(q[f] for f in tri)
    return q


def acoes(facts: dict) -> dict:
    """{data: ações} da capa (soma das classes), na base de hoje (corrige desdobramentos/grupamentos)."""
    u = ((facts.get("dei") or {}).get("EntityCommonStockSharesOutstanding") or {}).get("units", {}).get("shares", [])
    por, quando = {}, {}
    for f in u:
        if f["end"] < DESDE:
            continue
        por.setdefault(f["end"], {}).setdefault(f["accn"], set()).add(f["val"])
        quando[f["accn"]] = f.get("filed", "")
    serie = []
    for d in sorted(por):
        acc = max(por[d], key=lambda a: quando[a])   # o arquivamento mais recente para a data
        serie.append((d, float(sum(por[d][acc]))))
    if not serie:   # sem capa: média ponderada diluída
        w = ((facts.get("us-gaap") or {}).get("WeightedAverageNumberOfDilutedSharesOutstanding") or {}).get("units", {}).get("shares", [])
        vist = {}
        for f in w:
            if f["end"] >= DESDE and "start" in f and 80 <= _dias(f["start"], f["end"]) <= 100:
                vist[f["end"]] = float(f["val"])
        serie = sorted(vist.items())
    # desdobramentos: salto perto de uma razão exata entre duas datas seguidas
    out, mult = {}, 1.0
    fatores = []
    for (d0, v0), (d1, v1) in zip(serie, serie[1:]):
        if not v0 or not v1:
            continue
        r = v1 / v0
        for k in (2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 15, 20, 25, 30, 40, 50, 100):
            if abs(r / k - 1) < 0.08:
                fatores.append((d0, k))
            elif abs(r * k - 1) < 0.08:
                fatores.append((d0, 1 / k))
    for d, v in serie:
        m = 1.0
        for d0, k in fatores:
            if d <= d0:
                m *= k
        out[d] = {"on": v * m, "pn": 0.0}
    return out


def empresa(cik: int) -> dict | None:
    return extrai(json.loads(baixa(URL.format(cik), headers=SEC_UA, timeout=120)))


def extrai(d: dict) -> dict | None:
    facts = d.get("facts") or {}
    qs = {}
    for k, cs in DUR.items():
        for fim, v in trimestres(fatos(facts, cs, False)).items():
            qs.setdefault(fim, {})[k] = v
    # só trimestres com receita ou lucro
    qs = {f: v for f, v in qs.items() if "lucro_ctrl" in v or "lucro" in v}
    for v in qs.values():
        if "lucro" not in v and "lucro_ctrl" in v:
            v["lucro"] = v["lucro_ctrl"]
        if "lucro_ctrl" not in v:
            v["lucro_ctrl"] = v["lucro"]
    inst = {k: fatos(facts, cs, True) for k, cs in INST.items()}
    bal = {}
    for fim in sorted(set().union(*[set(x) for x in inst.values()])):
        g = lambda k: inst[k].get(fim)
        b = {}
        if g("ativo") is not None:
            b["ativo"] = g("ativo")
        if g("pl_ctrl") is not None:
            b["pl_ctrl"] = g("pl_ctrl")
        if g("pl") is not None:
            b["pl"] = g("pl")
        if g("_caixa") is not None:
            b["caixa"] = g("_caixa") + (g("_aplic") or 0)
        lp = g("_ltd") if g("_ltd") is not None else (None if g("_ltd_nc") is None else g("_ltd_nc") + (g("_ltd_c") or 0))
        if lp is None and g("_div_ifrs") is not None:
            lp = g("_div_ifrs")
        if lp is not None:
            b["divida"] = lp + (g("_curta") or 0)
        if "pl" in b or "pl_ctrl" in b:
            b.setdefault("pl", b.get("pl_ctrl"))
            b.setdefault("pl_ctrl", b.get("pl"))
            bal[fim] = b
    if not qs or not bal:
        return None
    ult4 = sorted(qs)[-4:]
    fin = not all("ebit" in qs[f] for f in ult4)
    for f in qs:
        if fin:
            qs[f].pop("ebit", None)
            qs[f].pop("da", None)
        elif "ebit" in qs[f] and "da" not in qs[f]:
            qs[f]["da"] = 0.0
    # balanço com dívida e caixa só faz sentido se a empresa informar os dois
    for b in bal.values():
        if not fin:
            b.setdefault("divida", 0.0)
            b.setdefault("caixa", 0.0)
    formas = sorted({f.get("form") for c in ("NetIncomeLoss", "ProfitLoss", "ProfitLossAttributableToOwnersOfParent")
                     for tax in ("us-gaap", "ifrs-full") for f in (((facts.get(tax) or {}).get(c) or {}).get("units", {}).get("USD", []))})
    return {"fin": fin, "q": dict(sorted(qs.items())), "bal": dict(sorted(bal.items())), "acoes": acoes(facts),
            "moeda": "USD", "nome": d.get("entityName"), "formularios": formas, "atualizado": dt.date.today().isoformat()}


def main() -> int:
    bdrs = (le_json(DADOS / "bdr" / "bdrs.json", {}) or {}).get("bdrs", {})
    alvo = {c: v["cik"] for c, v in bdrs.items() if v.get("cik")}
    out = le_json(DADOS / "bdr" / "sec.json.gz", {}) or {}
    ruins = []

    def um(item):
        cod, cik = item
        time.sleep(0.3)
        try:
            return cod, empresa(cik)
        except Exception as e:  # noqa: BLE001
            return cod, e
    with ThreadPoolExecutor(3) as ex:
        for cod, r in ex.map(um, sorted(alvo.items())):
            if isinstance(r, Exception):
                log(f"  SEC {cod}: {r}")
            elif r is None:
                ruins.append(cod)
                out.pop(f"BDR:{cod}", None)
            else:
                out[f"BDR:{cod}"] = r
    out = {k: v for k, v in out.items() if k[4:] in alvo}
    grava_json(DADOS / "bdr" / "sec.json.gz", dict(sorted(out.items())), gz=True)
    log(f"SEC: {len(out)} empresas com balanço em dólar; sem dados em dólar: {', '.join(ruins) or 'nenhuma'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
