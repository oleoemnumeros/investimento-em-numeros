import sys; sys.path.insert(0, "scripts")
from comum import CVM, baixa, csv_do_zip
z = baixa(f"{CVM}/DOC/DFP/DADOS/dfp_cia_aberta_2024.zip", timeout=600)
alvo = {"08.797.760/0001-83", "67.620.377/0001-14", "33.592.510/0001-54"}
for r in csv_do_zip(z, "dfp_cia_aberta_DVA_con_2024.csv"):
    if r["CNPJ_CIA"] in alvo and r["ORDEM_EXERC"] == "ÚLTIMO" and r["CD_CONTA"].startswith("7.08"):
        print(r["CNPJ_CIA"], r["CD_CONTA"], r["DS_CONTA"], r["VL_CONTA"])
