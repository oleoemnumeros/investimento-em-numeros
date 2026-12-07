"""Fatos relevantes, comunicados ao mercado e avisos aos acionistas recém-entregues à CVM, pela consulta pública do RAD
(rad.cvm.gov.br/ENET, a mesma lista do site da CVM), que mostra o documento minutos depois do envio.

A base aberta da CVM (IPE, lida em cvm.py) só é atualizada uma vez por semana; estes arquivos cobrem o intervalo até lá.
O gerador do site junta os dois, sem repetir documentos (pelo número de protocolo).

Saída: data/documentos/dias/AAAA-MM-DD.json  {cnpj: [["AAAA-MM-DD HH:MM", categoria, tipo, especie, assunto, link], ...]}
       um arquivo por dia de entrega (o git só guarda o que muda), mantidos por GUARDA dias.
Uso: python scripts/documentos_rad.py [--dias N]   (consulta hoje e os N-1 dias anteriores; padrão 2)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import time

import requests

from comum import DADOS, grava_json, le_json, log

RAD = "https://www.rad.cvm.gov.br/ENET/"
VER = RAD + "frmExibirArquivoIPEExterno.aspx?NumeroProtocoloEntrega={}"
PASTA = DADOS / "documentos" / "dias"
GUARDA = 21   # dias; a base semanal da CVM já cobre o que é mais antigo
CATEGORIAS = {"Fato Relevante", "Comunicado ao Mercado", "Aviso aos Acionistas"}   # as mesmas de cvm.CATEGORIAS_DOC
BRASILIA = dt.timezone(dt.timedelta(hours=-3))


def consulta(s: requests.Session, dia: dt.date) -> str:
    """Texto da lista de documentos do IPE entregues no dia (registros separados por "&*", campos por "$&")."""
    d = dia.strftime("%d/%m/%Y")
    corpo = {"dataDe": d, "dataAte": d, "empresa": "", "setorAtividade": "-1", "categoriaEmissor": "-1", "situacaoEmissor": "-1",
             "tipoParticipante": "-1", "dataReferencia": "", "categoria": "IPE_-1_-1_-1", "periodo": "2", "horaIni": "", "horaFim": "",
             "palavraChave": "", "ultimaDtRef": "false", "tipoEmpresa": "0", "token": "", "versaoCaptcha": ""}
    cab = {"Content-Type": "application/json; charset=utf-8", "X-Requested-With": "XMLHttpRequest", "Referer": RAD + "frmConsultaExternaCVM.aspx"}
    ult = None
    for t in range(4):
        try:
            r = s.post(RAD + "frmConsultaExternaCVM.aspx/ListarDocumentos", data=json.dumps(corpo), headers=cab, timeout=120)
            r.raise_for_status()
            j = r.json()["d"]
            if j.get("temErro") or str(j.get("SolicitarCaptcha", "N")).upper().startswith("S"):
                raise RuntimeError(f"RAD recusou: {j.get('msgErro') or 'pediu captcha'}")
            return j.get("dados") or ""
        except Exception as e:  # noqa: BLE001
            ult = e
            time.sleep(5 * (t + 1))
    raise RuntimeError(f"RAD {d}: {ult}")


def limpa(t: str) -> str:
    t = re.sub(r"<[^>]+>", "", t or "").strip()
    return "" if t in ("-", "") else t


def registros(texto: str, cd_cnpj: dict) -> dict:
    """{cnpj: [[entrega, categoria, tipo, especie, assunto, link]]} só das nossas empresas, das três categorias, documentos ativos."""
    out = {}
    for reg in texto.split("&*"):
        f = reg.split("$&")
        if len(f) < 12 or f[2].strip() not in CATEGORIAS or f[7].strip() != "Ativo":
            continue
        cod = re.sub(r"\D", "", f[0])
        cnpj = cd_cnpj.get(int(cod)) if cod else None
        prot = re.search(r"NumeroProtocoloEntrega=(\d+)", f[10]) or re.search(r"OpenDownloadDocumentos\('\d+','\d+','(\d+)'", f[10])
        m = re.search(r"(\d{2})/(\d{2})/(\d{4})\s+(\d{2}:\d{2})", f[6])
        if not cnpj or not prot or not m:
            continue
        entrega = f"{m[3]}-{m[2]}-{m[1]} {m[4]}"
        out.setdefault(cnpj, []).append([entrega, f[2].strip(), limpa(f[3]), "", limpa(f[11]), VER.format(prot[1])])
    for c in out:
        vistos, lst = set(), []
        for x in sorted(out[c], key=lambda x: x[0], reverse=True):
            if x[5] not in vistos:
                vistos.add(x[5])
                lst.append(x)
        out[c] = lst
    return dict(sorted(out.items()))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dias", type=int, default=2)
    a = ap.parse_args()
    PASTA.mkdir(parents=True, exist_ok=True)
    emp = le_json(DADOS / "empresas.json", {}) or {}
    cd_cnpj = {int(e["cd_cvm"]): c for c, e in emp.items() if str(e.get("cd_cvm") or "").isdigit()}
    hoje = dt.datetime.now(BRASILIA).date()
    s = requests.Session()
    s.headers["User-Agent"] = "Mozilla/5.0 (compatible; InvestimentoEmNumeros/1.0; dados publicos da CVM)"
    try:
        s.get(RAD + "frmConsultaExternaCVM.aspx", timeout=60)
    except Exception as e:  # noqa: BLE001
        log(f"RAD: página de consulta não abriu ({e}); tentando a lista mesmo assim")
    ok = 0
    for k in range(a.dias):
        dia = hoje - dt.timedelta(days=k)
        try:
            txt = consulta(s, dia)
        except Exception as e:  # noqa: BLE001
            log(f"RAD {dia}: {e}")
            continue
        ok += 1
        docs = registros(txt, cd_cnpj)
        arq = PASTA / f"{dia.isoformat()}.json"
        n = sum(len(v) for v in docs.values())
        if docs or arq.exists():
            grava_json(arq, docs)
        log(f"RAD {dia}: {txt.count('&*') + bool(txt)} documentos no IPE, {n} nossos ({len(docs)} empresas)")
        time.sleep(1)
    limite = (hoje - dt.timedelta(days=GUARDA)).isoformat()
    for arq in PASTA.glob("*.json"):
        if arq.stem < limite:
            arq.unlink()
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
