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
    # sem lucro operacional informado: EBIT ≈ lucro antes do IR + despesa de juros
    "_lair": ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
              "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments", "ProfitLossBeforeTax"],
    "_juros": ["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt", "FinanceCosts"],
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


def fatos(facts: dict, conceitos: list, instant: bool, moeda: str = "USD"):
    """{(início, fim) ou fim: valor} juntando os conceitos na ordem de preferência (último arquivamento vence)."""
    out = {}
    for c in conceitos:
        for tax in ("us-gaap", "ifrs-full"):
            u = ((facts.get(tax) or {}).get(c) or {}).get("units", {}).get(moeda)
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


def moeda_de(facts: dict) -> str | None:
    """Moeda do balanço: dólar (a maioria) ou real (empresas brasileiras listadas lá fora, como Inter, PagBank e StoneCo)."""
    n = {}
    for c in ("NetIncomeLoss", "ProfitLoss", "ProfitLossAttributableToOwnersOfParent", "Assets"):
        for tax in ("us-gaap", "ifrs-full"):
            for m, fs in (((facts.get(tax) or {}).get(c) or {}).get("units") or {}).items():
                n[m] = n.get(m, 0) + sum(1 for f in fs if f.get("end", "") >= "2023-01-01")
    for m in ("USD", "BRL"):
        if n.get(m):
            return m
    return None


def acoes_brutas(facts: dict) -> list:
    """[(data, ações)] como informadas (sem corrigir desdobramentos): capa dos formulários (soma das classes);
    sem capa (empresas que informam por classe), a média ponderada básica do trimestre."""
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
    if serie and serie[-1][0] >= (dt.date.today() - dt.timedelta(days=400)).isoformat():
        return serie
    for c in ("WeightedAverageNumberOfSharesOutstandingBasic", "WeightedAverageNumberOfDilutedSharesOutstanding"):
        w = ((facts.get("us-gaap") or {}).get(c) or {}).get("units", {}).get("shares", [])
        vist = {}
        for f in w:
            if f["end"] >= DESDE and "start" in f and 80 <= _dias(f["start"], f["end"]) <= 100:
                if f["end"] not in vist or f["filed"] > vist[f["end"]][1]:
                    vist[f["end"]] = (float(f["val"]), f["filed"])
        if vist:
            return sorted((d, v) for d, (v, _) in vist.items())
    return serie


def acoes(facts: dict) -> dict:
    """{data: ações} da capa (soma das classes), na base de hoje (corrige desdobramentos/grupamentos)."""
    serie = acoes_brutas(facts)
    # desdobramentos: salto perto de uma razão exata entre duas datas seguidas
    out, mult = {}, 1.0
    fatores = []
    for (d0, v0), (d1, v1) in zip(serie, serie[1:]):
        if not v0 or not v1:
            continue
        r = v1 / v0
        for k in (2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 15, 20, 25, 30, 40, 50, 100):
            if abs(r / k - 1) < 0.08:
                fatores.append((d0, k, d1))
            elif abs(r * k - 1) < 0.08:
                fatores.append((d0, 1 / k, d1))
    for d, v in serie:
        m = 1.0
        for d0, k, _ in fatores:
            if d <= d0:
                m *= k
        out[d] = {"on": v * m, "pn": 0.0}
    return out, fatores


def ajusta_fin(qs: dict, bal: dict, fin: bool):
    """Financeira (banco, seguradora, corretora): sem EBITDA nem dívida líquida, como nas ações."""
    for v in qs.values():
        if fin:
            v.pop("ebit", None)
            v.pop("da", None)
        elif "ebit" in v and "da" not in v:
            v["da"] = 0.0
    for b in bal.values():
        if not fin:
            b.setdefault("divida", 0.0)
            b.setdefault("caixa", 0.0)


FIN_SIC = (6000, 6411)


FORMS_DOC = {"10-K", "10-Q", "8-K", "20-F", "40-F", "6-K", "DEF 14A", "10-K/A", "20-F/A"}


# setor pelo código SIC da SEC (faixas), em português
SETORES = [((2833, 2836), "Farmacêuticas e biotecnologia"), ((3841, 3851), "Equipamentos médicos"), ((8000, 8099), "Serviços de saúde"),
           ((6324, 6324), "Planos de saúde"), ((3674, 3674), "Semicondutores"), ((3559, 3559), "Equipamentos para semicondutores"),
           ((3570, 3579), "Computadores e hardware"), ((3660, 3669), "Equipamentos de telecomunicação"), ((3670, 3679), "Componentes eletrônicos"),
           ((7370, 7379), "Software e serviços de internet"), ((4800, 4899), "Telecomunicações e mídia"), ((7810, 7819), "Entretenimento"),
           ((6020, 6029), "Bancos"), ((6000, 6099), "Bancos e crédito"), ((6100, 6199), "Crédito e pagamentos"), ((6200, 6299), "Corretoras e gestoras"),
           ((6300, 6411), "Seguros"), ((6500, 6799), "Holdings e investimentos"), ((1300, 1399), "Petróleo e gás"), ((2900, 2999), "Petróleo e gás"),
           ((1000, 1499), "Mineração"), ((4900, 4999), "Energia elétrica e saneamento"), ((2000, 2099), "Alimentos e bebidas"),
           ((5960, 5969), "Comércio eletrônico"), ((5200, 5999), "Varejo"), ((3711, 3716), "Automóveis"), ((3720, 3729), "Aeroespacial e defesa"),
           ((3760, 3769), "Aeroespacial e defesa"), ((3500, 3569), "Máquinas e equipamentos"), ((3580, 3599), "Máquinas e equipamentos"),
           ((4000, 4799), "Transporte e logística"), ((7000, 7099), "Hotéis e turismo"), ((5800, 5899), "Restaurantes"),
           ((2800, 2899), "Químicos"), ((3000, 3099), "Borracha e plásticos"), ((3100, 3199), "Calçados e vestuário"), ((2300, 2399), "Calçados e vestuário"),
           ((1500, 1799), "Construção"), ((3600, 3699), "Equipamentos elétricos"), ((3800, 3899), "Instrumentos"), ((2000, 3999), "Indústria"),
           ((7000, 8999), "Serviços")]


def setor_sic(sic) -> str:
    try:
        n = int(sic)
    except (TypeError, ValueError):
        return ""
    return next((nome for (a, b), nome in SETORES if a <= n <= b), "")


def documentos(cik: int) -> tuple[list, dict]:
    """Últimos formulários entregues à SEC: [data, formulário, itens do 8-K, descrição, link], e o cadastro (setor, país)."""
    d = json.loads(baixa(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", headers=SEC_UA, timeout=60))
    cad = {"sic": d.get("sic"), "sic_desc": d.get("sicDescription"), "setor": setor_sic(d.get("sic")),
           "estado": d.get("stateOfIncorporation"), "exercicio": d.get("fiscalYearEnd"),
           "bolsas": d.get("exchanges") or [], "tickers": d.get("tickers") or [], "site": d.get("website") or ""}
    r = (d.get("filings") or {}).get("recent") or {}
    out = []
    for i, f in enumerate(r.get("form", [])):
        if f not in FORMS_DOC:
            continue
        acc = r["accessionNumber"][i].replace("-", "")
        doc = r["primaryDocument"][i]
        link = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{doc}" if doc else f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/"
        out.append([r["filingDate"][i], f, (r.get("items") or [""] * (i + 1))[i] or "", (r.get("primaryDocDescription") or [""] * (i + 1))[i] or "", link])
        if len(out) >= 60:
            break
    return out, cad


def empresa(cik: int) -> dict | None:
    r = extrai(json.loads(baixa(URL.format(cik), headers=SEC_UA, timeout=120)))
    if r is not None:
        try:
            time.sleep(0.15)
            r["docs"], r["cadastro"] = documentos(cik)
            sic = int(r["cadastro"].get("sic") or 0)
            if sic:   # o setor da SEC decide se é financeira (bancos, crédito, corretoras e seguradoras: SIC 6000 a 6411)
                fin = FIN_SIC[0] <= sic <= FIN_SIC[1]
                if fin != r["fin"] and (fin or all("ebit" in v for v in list(r["q"].values())[-4:])):
                    r["fin"] = fin
                    ajusta_fin(r["q"], r["bal"], fin)
        except Exception as e:  # noqa: BLE001
            log(f"  documentos SEC {cik}: {e}")
    return r


def extrai(d: dict) -> dict | None:
    facts = d.get("facts") or {}
    moeda = moeda_de(facts)
    if not moeda:
        return None
    qs = {}
    for k, cs in DUR.items():
        for fim, v in trimestres(fatos(facts, cs, False, moeda)).items():
            qs.setdefault(fim, {})[k] = v
    # só trimestres com receita ou lucro
    qs = {f: v for f, v in qs.items() if "lucro_ctrl" in v or "lucro" in v}
    for v in qs.values():
        if "lucro" not in v and "lucro_ctrl" in v:
            v["lucro"] = v["lucro_ctrl"]
        if "lucro_ctrl" not in v:
            v["lucro_ctrl"] = v["lucro"]
    inst = {k: fatos(facts, cs, True, moeda) for k, cs in INST.items()}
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
    for v in qs.values():
        lair, juros = v.pop("_lair", None), v.pop("_juros", None)
        if "ebit" not in v and lair is not None:
            v["ebit"] = lair + (juros or 0.0)
            v["ebit_aprox"] = 1
    ult4 = sorted(qs)[-4:]
    fin = not all("ebit" in qs[f] for f in ult4)   # sem EBIT: tratada como financeira (o setor da SEC confirma depois)
    ajusta_fin(qs, bal, fin)
    formas = sorted({f.get("form") for c in ("NetIncomeLoss", "ProfitLoss", "ProfitLossAttributableToOwnersOfParent")
                     for tax in ("us-gaap", "ifrs-full") for f in (((facts.get(tax) or {}).get(c) or {}).get("units", {}).get("USD", []))})
    dps = {}
    for c in ("CommonStockDividendsPerShareDeclared", "CommonStockDividendsPerShareCashPaid"):
        u = ((facts.get("us-gaap") or {}).get(c) or {}).get("units", {}).get(moeda + "/shares", [])
        dur = {}
        for f in u:
            if "start" in f and f["end"] >= DESDE:
                k = (f["start"], f["end"])
                if k not in dur or f["filed"] > dur[k][1]:
                    dur[k] = (float(f["val"]), f["filed"])
        for fim, v in trimestres({k: v for k, (v, _) in dur.items()}).items():
            dps.setdefault(fim, round(v, 6))
    hoje = dt.date.today()
    brutas = [x for x in acoes_brutas(facts) if x[0] >= (hoje - dt.timedelta(days=3 * 365)).isoformat()]
    acs, desd = acoes(facts)
    return {"fin": fin, "q": dict(sorted(qs.items())), "bal": dict(sorted(bal.items())), "acoes": acs, "desdobramentos": desd,
            "acoes_brutas": brutas, "dps": dict(sorted(dps.items())), "moeda": moeda, "nome": d.get("entityName"), "formularios": formas, "atualizado": dt.date.today().isoformat()}


RAZOES = sorted({*range(1, 151), 160, 175, 180, 200, 220, 240, 250, 300, 400, 500, 1000} | {1 / k for k in (2, 3, 4, 5, 8, 10, 20, 25, 50, 100)})


def razao(emitidas: float | None, brutas: list, r_div: float | None) -> tuple[float | None, str]:
    """BDRs por ação. A B3 informa as BDRs emitidas = ações da empresa (numa data recente) × proporção.
    1) Exata: alguma contagem de ações da SEC dos últimos 15 meses dá um número redondo quase exato (±0,15%), diferente de 1
       (em algumas BDRs antigas a B3 informa as ações da empresa, sem a proporção, e a conta dá 1 por engano).
    2) Dividendos: dividendo por ação (SEC) × 0,7 ÷ dividendo por BDR (B3) perto de um número redondo
       (±2,5% até 20; ±1% acima, onde os vizinhos ficam mais perto).
    3) Aproximada: conta com a contagem mais recente perto de um número redondo (±4%) e confirmada pelos dividendos (±12%).
    Fora isso, fica sem proporção (a página mostra só cotação e dividendos) até ser conferida à mão."""
    hoje = dt.date.today()
    # só contagens depois do último desdobramento/grupamento da empresa (antes dele a conta daria outro número redondo)
    corte = (hoje - dt.timedelta(days=456)).isoformat()
    for (d0, v0), (d1, v1) in zip(brutas, brutas[1:]):
        if v0 and v1 and not 0.6 < v1 / v0 < 1.6:
            corte = max(corte, d1)
    recentes = [x for x in brutas if x[0] >= corte]
    perto = lambda x: min(RAZOES, key=lambda k: abs(x / k - 1))
    if emitidas and recentes:
        for d, n in sorted(recentes, reverse=True):
            x = emitidas / n
            r = perto(x)
            if r != 1 and abs(x / r - 1) <= 0.0015:
                return r, f"exata ({d})"
    rd = perto(r_div) if r_div else None
    # a conta pelos dividendos tem erro de 1% a 3% (câmbio, arredondamento): só decide sozinha quando os números redondos vizinhos ficam longe
    if rd and abs(r_div / rd - 1) <= (0.025 if rd <= 20 else 0.01) and rd != 1:
        return rd, f"dividendos ({r_div:.2f})"
    if emitidas and brutas:
        x = emitidas / brutas[-1][1]
        r = perto(x)
        if r_div and abs(x / r - 1) <= 0.04 and abs(r_div / r - 1) <= 0.12:
            return r, f"aproximada ({x:.3f}) e dividendos ({r_div:.2f})"
        return None, f"não confirmada: ações {x:.3f}{f', dividendos {r_div:.2f}' if r_div else ''}"
    return None, "sem BDRs emitidas na B3 ou ações na SEC" + (f", dividendos {r_div:.2f}" if r_div else "")


def razao_dividendos(prov_b3: dict, dps: dict, ptax: dict, formularios: list, isin: str | None = None) -> float | None:
    """Proporção pelos dividendos dos últimos 12 meses: dividendo por ação (SEC, US$) × 0,7 (30% retidos nos EUA)
    ÷ dividendo por BDR (B3, R$) convertido pelo PTAX da data-com. Só empresas americanas (10-K) que pagam todo trimestre."""
    import bisect
    if "10-K" not in formularios or not dps:
        return None
    hoje = dt.date.today()
    ini = (hoje - dt.timedelta(days=365)).isoformat()
    datas = sorted(ptax)
    usd_bdr = 0.0
    n = 0
    for x in (prov_b3 or {}).get("dinheiro", []):
        try:
            com = dt.datetime.strptime(x.get("com") or "", "%d/%m/%Y").date().isoformat()
            v = float(str(x.get("valor")).replace(".", "").replace(",", "."))
        except ValueError:
            continue
        if com <= ini or "DIVID" not in (x.get("tipo") or "").upper() or (isin and x.get("isin") != isin):
            continue
        i = bisect.bisect_right(datas, com) - 1
        if i < 0:
            continue
        usd_bdr += v / ptax[datas[i]]
        n += 1
    ult = [v for f, v in sorted(dps.items()) if f >= (hoje - dt.timedelta(days=455)).isoformat()][-4:]
    if n < 3 or len(ult) < 4 or not usd_bdr or min(ult) <= 0 or max(ult) / min(ult) > 1.5:
        return None   # dividendo irregular (especial, trimestre zerado, aumento grande): a conta não serve
    return sum(ult) * 0.7 / usd_bdr


def main() -> int:
    bdrs = (le_json(DADOS / "bdr" / "bdrs.json", {}) or {}).get("bdrs", {})
    prov = le_json(DADOS / "bdr" / "proventos.json", {}) or {}
    ptax = le_json(DADOS / "bdr" / "ptax.json", {}) or {}
    ativos = le_json(DADOS / "precos" / "ativos.json", {}) or {}
    alvo = {c: v["cik"] for c, v in bdrs.items() if v.get("cik")}
    out = le_json(DADOS / "bdr" / "sec.json.gz", {}) or {}
    ruins, sem_razao = [], []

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
                v = bdrs[cod]
                velho = out.get(f"BDR:{cod}") or {}
                conf_ant = velho.get("razao_conf") or ""
                ant = velho.get("razao") if conf_ant.startswith(("exata", "dividendos", "aproximada", "conferida")) else None
                isin = (ativos.get((v.get("tickers") or [""])[0]) or {}).get("isin")   # só a BDR principal (ex.: GOGL34, não GOGL35)
                r_div = razao_dividendos(prov.get(cod), r.get("dps") or {}, ptax, r.get("formularios") or [], isin) if r.get("moeda") == "USD" else None
                rz, como = razao(v.get("emitidas_b3"), r.get("acoes_brutas") or [], r_div)
                if v.get("razao_manual"):
                    rz, como = v["razao_manual"], "conferida à mão"
                elif rz is None and ant:   # já confirmada antes: mantém até a B3 atualizar a quantidade emitida
                    rz, como = ant, f"mantida ({como})"
                r["razao"], r["razao_como"] = rz, como
                r["razao_conf"] = conf_ant if como.startswith("mantida") else (como if rz else "")
                if rz is None or como.startswith("mantida"):
                    sem_razao.append(f"{cod} ({como})")
                out[f"BDR:{cod}"] = r
    out = {k: v for k, v in out.items() if k[4:] in alvo}
    grava_json(DADOS / "bdr" / "sec.json.gz", dict(sorted(out.items())), gz=True)
    log(f"SEC: {len(out)} empresas com balanço (US$ ou R$), {sum(1 for v in out.values() if v.get('razao'))} com proporção; "
        f"sem balanço em US$ ou R$: {', '.join(ruins) or 'nenhuma'}")
    log("  proporções: " + "; ".join(f"{k[4:]} {v.get('razao')} {v.get('razao_como')}" for k, v in sorted(out.items())))
    if sem_razao:
        log(f"  ATENÇÃO: proporção não confirmada ({len(sem_razao)}): " + "; ".join(sem_razao) + " (conferir e, se preciso, fixar em data/manuais/bdr_sec.json)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
