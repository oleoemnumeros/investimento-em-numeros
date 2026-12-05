"""ETFs negociados na B3 (código BDI 14, fora FIIs, Fiagros, FI-Infra e FIPs).

Os ETFs não aparecem nos dados abertos da CVM (informe diário e carteira), então tudo vem da B3:
- cotação (do robô de preços), proventos dos ETFs que distribuem (lista da B3, acumulando o histórico);
- composição dos ETFs de ações do Brasil pela carteira do dia do índice que replicam (Ibovespa, SMLL, IDIV...).
Grupo (ações Brasil, exterior, renda fixa, cripto, ouro e commodities) pela regra do nome da B3, corrigível em
data/manuais/etfs.json, que também diz o índice de cada ETF.
Saídas: data/etf/etfs.json, data/etf/proventos.json, data/etf/indices.json
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import re
import statistics
import time
from concurrent.futures import ThreadPoolExecutor

from comum import DADOS, baixa, grava_json, le_json, log
from fiis import proventos_fundo
from fiagro_infra import classe_pelo_nome
from proventos import IBOV

PASTA = DADOS / "etf"
LIQ_MIN = 20_000
HOJE = dt.date.today()
REGRAS = [("cripto", r"HASH|BITCOIN|\bBTC|ETHER|\bETH\b|SOLANA|XRP|DEFI|WEB3|\bCOIN|FOMO|HYPE|BITC|BITI|ABTC|HODL|NUBITCOIN|^QR |DIG YLD"),
          ("ouro", r"OURO|GOLD|PRATA|COMMODIT|MILHO|BOI G|GLDX|GOLB|GLDI"),
          ("rf", r"ISENTO|IMAB|IRFM|FIXA|FIXX|B5P2|US BND|BNDX|USDB|DOLAR|DVER|\bREAL\b|SP\+RF"),
          ("acoes", r"IBOV|SMAL|SMLL|IDIV|IFNC|IMAT|BRAX|PIBB|DIVD|SMIC|LOWVOL|HIGHBT|BRMAIS|REND IBOV|SMALL|IFIX|\bVALOR\b"),
          ("exterior", r".")]


def grupo(nome: str) -> str:
    n = (nome or "").upper()
    return next(c for c, rx in REGRAS if re.search(rx, n))


def carteira_indice(ix: str) -> dict:
    ativos, pg = {}, 1
    while True:
        q = base64.b64encode(json.dumps({"language": "pt-br", "pageNumber": pg, "pageSize": 120, "index": ix, "segment": "1"}, separators=(",", ":")).encode()).decode()
        d = json.loads(baixa(IBOV.format(q), tentativas=3, timeout=60))
        for x in d.get("results") or []:
            ativos[x["cod"].strip()] = float(str(x.get("part") or "0").replace(".", "").replace(",", "."))
        if pg >= int((d.get("page") or {}).get("totalPages") or 1):
            break
        pg += 1
    return {"data": (d.get("header") or {}).get("date"), "ativos": ativos}


def main() -> int:
    PASTA.mkdir(parents=True, exist_ok=True)
    manual = {k: v for k, v in (le_json(DADOS / "manuais" / "etfs.json", {}) or {}).items() if not k.startswith("_")}
    ativos = le_json(DADOS / "precos" / "ativos.json", {}) or {}
    series = {}
    for ano in (HOJE.year - 1, HOJE.year):
        for tk, ls in (le_json(DADOS / "precos" / f"{ano}.json.gz", {}) or {}).items():
            a = ativos.get(tk) or {}
            if a.get("bdi") == "14" and (a.get("especie") or "").startswith("CI"):
                series.setdefault(tk, []).extend(ls)
    datas = sorted({l[0] for v in series.values() for l in v[-80:]})[-60:]
    etfs = {}
    for tk, ls in sorted(series.items()):
        nome = ativos[tk].get("nome") or tk
        m = manual.get(tk) or {}
        if m.get("ignorar") or classe_pelo_nome(nome) or nome.upper().startswith(("FII ", "FIP")):
            continue
        v = [l[5] for l in ls if datas and l[0] >= datas[0]]
        vol = statistics.median(v) if v else 0
        if vol < LIQ_MIN:
            continue
        etfs[tk] = {"nome": m.get("nome") or nome, "cat": m.get("cat") or grupo(nome), "indice": m.get("indice"), "ix": m.get("ix"),
                    "isin": ativos[tk].get("isin"), "liq": round(vol)}
    log(f"ETFs com liquidez ≥ R$ {LIQ_MIN:,.0f}/dia: {len(etfs)} — " + ", ".join(f"{c}: {sum(1 for x in etfs.values() if x['cat'] == c)}"
                                                                         for c in ("acoes", "exterior", "rf", "cripto", "ouro")))

    # proventos (B3), acumulando o histórico (a B3 só devolve os ~12 mais recentes)
    prov = le_json(PASTA / "proventos.json", {}) or {}

    def um(cod):
        time.sleep(0.25)
        try:
            return cod, proventos_fundo(cod)
        except Exception as e:  # noqa: BLE001
            return cod, e
    erros = 0
    with ThreadPoolExecutor(4) as ex:
        for cod, r in ex.map(um, sorted({t[:4] for t in etfs})):
            if isinstance(r, Exception):
                erros += 1
                continue
            velho = (prov.get(cod) or {}).get("dinheiro", [])
            chave = lambda x: (x.get("isin"), x.get("com"), x.get("valor"), x.get("tipo"))   # noqa: E731
            vistos = {chave(x) for x in r["dinheiro"]}
            r["dinheiro"] += [x for x in velho if chave(x) not in vistos]
            prov[cod] = r
    grava_json(PASTA / "proventos.json", dict(sorted(prov.items())))
    log(f"proventos de ETFs: {sum(1 for c in prov if prov[c].get('dinheiro'))} ETFs com proventos, {erros} erros")

    # carteiras dos índices (composição dos ETFs de ações do Brasil)
    ixs = le_json(PASTA / "indices.json", {}) or {}
    for ix in sorted({x["ix"] for x in etfs.values() if x.get("ix")}):
        try:
            r = carteira_indice(ix)
            if r["ativos"]:
                ixs[ix] = r
        except Exception as e:  # noqa: BLE001
            log(f"  índice {ix}: {e}")
        time.sleep(0.3)
    grava_json(PASTA / "indices.json", ixs)
    log(f"carteiras de índices: {', '.join(f'{k} ({len(v['ativos'])})' for k, v in sorted(ixs.items()))}")
    grava_json(PASTA / "etfs.json", {"atualizado": HOJE.isoformat(), "liq_min": LIQ_MIN, "etfs": etfs})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
