import sys; sys.path.insert(0, "scripts")
from comum import CVM, baixa, csv_do_zip
alvo = {"84.429.695/0001-11", "33.592.510/0001-54", "60.872.504/0001-23"}
for ano in (2020, 2024, 2025):
    z = baixa(f"{CVM}/DOC/DFP/DADOS/dfp_cia_aberta_{ano}.zip", timeout=600)
    for r in csv_do_zip(z, f"dfp_cia_aberta_DFC_MI_con_{ano}.csv"):
        if r["CNPJ_CIA"] in alvo and r["ORDEM_EXERC"] == "ÚLTIMO" and r["CD_CONTA"].startswith("6.03"):
            print(ano, r["CNPJ_CIA"][:10], r["CD_CONTA"], r["DS_CONTA"][:70], r["VL_CONTA"])
