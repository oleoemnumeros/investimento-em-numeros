"""Tesouro Direto: taxas e preços diários dos títulos (Tesouro Transparente, desde 2002) e os indicadores do Banco Central
(Selic meta, CDI, IPCA 12 meses e TR) que as simulações usam.

Guarda o histórico completo só dos títulos que ainda não venceram. Saída: data/tesouro/titulos.json.gz
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json

from comum import DADOS, baixa, grava_json, le_json, log

CKAN = "https://www.tesourotransparente.gov.br/ckan/api/3/action/package_show?id=df56aa42-484a-4a59-8184-7676580c81e3"
SGS = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{}/dados/ultimos/{}?formato=json"
PASTA = DADOS / "tesouro"
HOJE = dt.date.today()
# tipo do título -> (slug da página, código curto para a carteira)
TIPOS = {"Tesouro Selic": ("selic", "SELIC"), "Tesouro Prefixado": ("prefixado", "PRE"),
         "Tesouro Prefixado com Juros Semestrais": ("prefixado-juros-semestrais", "PREJ"), "Tesouro IPCA+": ("ipca", "IPCA"),
         "Tesouro IPCA+ com Juros Semestrais": ("ipca-juros-semestrais", "IPCAJ"), "Tesouro IGPM+ com Juros Semestrais": ("igpm-juros-semestrais", "IGPMJ"),
         "Tesouro Educa+": ("educa", "EDUCA"), "Tesouro Renda+ Aposentadoria Extra": ("renda", "RENDA")}


def iso(d: str) -> str:
    return f"{d[6:10]}-{d[3:5]}-{d[0:2]}"


def num(v):
    try:
        return float(str(v).replace(".", "").replace(",", ".")) if v not in (None, "") else None
    except ValueError:
        return None


def sgs(codigo: int, n: int = 1):
    d = json.loads(baixa(SGS.format(codigo, n), timeout=60))
    return [(iso(x["data"]), float(x["valor"])) for x in d]


def main() -> int:
    PASTA.mkdir(parents=True, exist_ok=True)
    pacote = json.loads(baixa(CKAN, timeout=120))
    url = next(r["url"] for r in pacote["result"]["resources"] if (r.get("format") or "").upper() == "CSV")
    rows = csv.DictReader(io.StringIO(baixa(url, timeout=600).decode("latin-1")), delimiter=";")
    tit = {}
    for r in rows:
        tipo = (r.get("Tipo Titulo") or "").strip()
        venc = iso(r.get("Data Vencimento") or "")
        if tipo not in TIPOS or venc < HOJE.isoformat():
            continue
        slug, cod = TIPOS[tipo]
        k = f"{tipo}|{venc}"
        t = tit.setdefault(k, {"tipo": tipo, "venc": venc, "h": []})
        t["h"].append([iso(r["Data Base"]), num(r.get("Taxa Compra Manha")), num(r.get("Taxa Venda Manha")),
                       num(r.get("PU Compra Manha")), num(r.get("PU Venda Manha"))])
    ult = max((t["h"] and max(x[0] for x in t["h"])) or "" for t in tit.values())
    # slug e código: tipo + ano do vencimento (+ mês se houver dois no mesmo ano)
    # o ano no nome do Renda+ e do Educa+ é o do início das parcelas (o vencimento é a última: 20 e 5 anos depois)
    recuo = {"Tesouro Renda+ Aposentadoria Extra": 19, "Tesouro Educa+": 4}
    por = {}
    for k, t in tit.items():
        t["h"].sort()
        t["ano"] = str(int(t["venc"][:4]) - recuo.get(t["tipo"], 0))
        por.setdefault((t["tipo"], t["ano"]), []).append(k)
    for (tipo, ano), ks in por.items():
        slug, cod = TIPOS[tipo]
        for k in ks:
            extra = f"-{tit[k]['venc'][5:7]}" if len(ks) > 1 else ""
            tit[k]["slug"] = f"{slug}-{ano}{extra}"
            tit[k]["cod"] = f"TD{cod}{ano}{extra.replace('-', '')}"
            t = tit[k]
            hoje = t["h"][-1] if t["h"] else None
            t["a_venda"] = bool(hoje and hoje[0] == ult and (hoje[1] or 0) > 0)
    ind = {}
    for nome, cod, n in (("selic", 432, 1), ("cdi", 4389, 1), ("ipca12", 13522, 1), ("tr", 226, 1)):
        try:
            d, v = sgs(cod, n)[-1]
            ind[nome] = {"data": d, "valor": v}
        except Exception as e:  # noqa: BLE001
            log(f"  SGS {cod}: {e}")
            ind[nome] = (le_json(PASTA / "titulos.json.gz", {}) or {}).get("indicadores", {}).get(nome)
    grava_json(PASTA / "titulos.json.gz", {"atualizado": HOJE.isoformat(), "data_base": ult, "indicadores": ind,
                                           "titulos": dict(sorted(tit.items()))}, gz=True)
    log(f"Tesouro Direto: {len(tit)} títulos não vencidos ({sum(1 for t in tit.values() if t['a_venda'])} com taxa de compra em {ult}); "
        + ", ".join(f"{k} {v['valor'] if v else '–'}" for k, v in ind.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
