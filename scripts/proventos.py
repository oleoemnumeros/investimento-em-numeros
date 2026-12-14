"""Proventos (dividendos, JCP, rendimentos) e eventos de desdobramento/grupamento/bonificação, pela API pública da B3
(a mesma da página de cada empresa listada em b3.com.br).

Saída: data/proventos.json  {"<emissor>": {"dinheiro": [...], "acoes": [...], "atualizado": data}}
Uso: python scripts/proventos.py
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import time
from concurrent.futures import ThreadPoolExecutor

from comum import DADOS, baixa, grava_json, le_json, log

API = "https://sistemaswebb3-listados.b3.com.br/listedCompaniesProxy/CompanyCall/GetListedSupplementCompany/{}"
HIST = "https://sistemaswebb3-listados.b3.com.br/listedCompaniesProxy/CompanyCall/GetListedCashDividends/{}"
IBOV = "https://sistemaswebb3-listados.b3.com.br/indexProxy/indexCall/GetPortfolioDay/{}"


def emissor(cod: str):
    q = base64.b64encode(json.dumps({"issuingCompany": cod, "language": "pt-br"}, separators=(",", ":")).encode()).decode()
    d = json.loads(baixa(API.format(q), tentativas=3, timeout=60).decode("utf-8"))
    d = d[0] if isinstance(d, list) and d else {}
    din = [{"isin": x.get("isinCode") or x.get("assetIssued"), "tipo": (x.get("label") or "").strip(), "com": x.get("lastDatePrior"),
            "pagamento": x.get("paymentDate"), "valor": x.get("rate"), "aprovado": x.get("approvedOn"), "ref": x.get("relatedTo")}
           for x in d.get("cashDividends") or []]
    aco = [{"isin": x.get("isinCode") or x.get("assetIssued"), "tipo": (x.get("label") or "").strip(), "com": x.get("lastDatePrior"),
            "fator": x.get("factor"), "aprovado": x.get("approvedOn")} for x in d.get("stockDividends") or []]
    nome = (d.get("tradingName") or "").strip()
    return {"dinheiro": din, "acoes": aco, "acoes_totais": d.get("totalNumberShares"), "nome_pregao": nome,
            "historico": historico(nome) if nome else [], "atualizado": dt.date.today().isoformat()}


def historico(nome_pregao: str) -> list:
    """Todos os proventos em dinheiro desde a listagem (sem a data de pagamento, que a B3 só dá para os recentes)."""
    out, pg = [], 1
    while True:
        q = base64.b64encode(json.dumps({"language": "pt-br", "pageNumber": pg, "pageSize": 120, "tradingName": nome_pregao},
                                        separators=(",", ":")).encode()).decode()
        d = json.loads(baixa(HIST.format(q), tentativas=3, timeout=60).decode("utf-8"))
        for x in d.get("results") or []:
            out.append({"classe": (x.get("typeStock") or "").strip(), "tipo": (x.get("corporateAction") or "").strip(),
                        "valor": x.get("valueCash"), "com": x.get("lastDatePriorEx"), "aprovado": x.get("dateApproval"),
                        "cotas": x.get("quotedPerShares")})
        tot = int((d.get("page") or {}).get("totalPages") or 1)
        if pg >= tot or pg >= 20:
            return out
        pg += 1
        time.sleep(0.3)


def ibovespa():
    """Carteira do dia do Ibovespa (código e participação %)."""
    ativos, pg = {}, 1
    while True:
        q = base64.b64encode(json.dumps({"language": "pt-br", "pageNumber": pg, "pageSize": 120, "index": "IBOV", "segment": "1"},
                                        separators=(",", ":")).encode()).decode()
        d = json.loads(baixa(IBOV.format(q), tentativas=3, timeout=60).decode("utf-8"))
        for x in d.get("results") or []:
            ativos[x["cod"].strip()] = float(str(x.get("part") or "0").replace(".", "").replace(",", "."))
        if pg >= int((d.get("page") or {}).get("totalPages") or 1):
            break
        pg += 1
    return {"data": (d.get("header") or {}).get("date"), "ativos": ativos}


def main() -> int:
    emp = le_json(DADOS / "empresas.json", {})
    cods = sorted({t["ticker"][:4] for e in emp.values() for t in e["tickers"]})
    out = le_json(DADOS / "proventos.json", {})
    erros = 0

    def um(c):
        time.sleep(0.3)
        try:
            return c, emissor(c)
        except Exception as e:  # noqa: BLE001
            return c, e

    with ThreadPoolExecutor(max_workers=3) as ex:
        for c, r in ex.map(um, cods):
            if isinstance(r, Exception):
                erros += 1
                if erros <= 5:
                    log(f"  {c}: {r}")
            else:
                # a B3 só devolve os proventos recentes com data de pagamento: os que saíram da lista ficam guardados,
                # para o calendário de pagamentos ganhar histórico (a versão nova de um mesmo provento substitui a velha)
                chave = lambda x: (x.get("isin"), x.get("com"), x.get("tipo"), str(x.get("valor")))  # noqa: E731
                novos = {chave(x) for x in r["dinheiro"]}
                r["dinheiro"] += [x for x in (out.get(c) or {}).get("dinheiro", []) if chave(x) not in novos]
                out[c] = r
    grava_json(DADOS / "proventos.json", dict(sorted(out.items())))
    try:
        ib = ibovespa()
        if len(ib["ativos"]) > 50:
            grava_json(DADOS / "ibovespa.json", ib)
            log(f"ibovespa: {len(ib['ativos'])} ativos na carteira de {ib['data']}")
    except Exception as e:  # noqa: BLE001
        log(f"ibovespa: falhou ({e})")
    log(f"proventos: {len(cods)} emissores, {erros} erros, {sum(len(v['dinheiro']) for v in out.values())} recentes, {sum(len(v.get('historico', [])) for v in out.values())} no histórico")
    return 1 if erros == len(cods) else 0


if __name__ == "__main__":
    raise SystemExit(main())
