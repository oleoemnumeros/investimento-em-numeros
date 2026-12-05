import sys, json; sys.path.insert(0, "scripts")
import cvm
alvo = {"84.429.695/0001-11", "33.000.167/0001-01", "60.872.504/0001-23", "00.000.000/0001-91", "33.592.510/0001-54", "02.474.103/0001-19", "61.532.644/0001-15"}
for ano in (2024, 2025):
    p = cvm.extrai("DFP", ano, True, alvo)
    print(ano, json.dumps(p["dva"], ensure_ascii=False))
    for k, v in p["acum"].items():
        if k.split("|")[2][5:] == "12-31" and k.split("|")[1][5:] == "01-01":
            print("  lucro", k, v.get("lucro_ctrl"))
