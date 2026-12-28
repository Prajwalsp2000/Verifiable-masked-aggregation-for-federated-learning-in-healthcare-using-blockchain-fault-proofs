"""python fl/prepare_sepsis.py <folder with A/*.psv and B/*.psv> -> data/sepsis_first6h.csv.gz
One row per ICU stay of the PhysioNet/CinC 2019 training sets. Inputs from the first six ICU hours: the last
value of every variable, and the mean, minimum and maximum of the vital signs. Outcome: the sepsis label turns positive after hour six. Stays already positive by then, or
without a record after hour six, are left out."""
import glob, os, sys
from multiprocessing import Pool
import pandas as pd

H = 6
VITALS = ["HR", "O2Sat", "Temp", "SBP", "MAP", "DBP", "Resp"]


def one(f):
    d = pd.read_csv(f, sep="|"); a = d[d.ICULOS <= H]; b = d[d.ICULOS > H]
    r = {"hospital": os.path.basename(os.path.dirname(f)), "stay": os.path.basename(f)[:-4], "status": "ok"}
    if a.SepsisLabel.max() == 1: r["status"] = "early"
    elif len(a) == 0 or len(b) == 0: r["status"] = "no_window"
    last = a.drop(columns=["ICULOS", "SepsisLabel"]).ffill()
    r.update(last.iloc[-1] if len(last) else {})
    for v in VITALS:
        r[v + "_mean"], r[v + "_min"], r[v + "_max"] = a[v].mean(), a[v].min(), a[v].max()
    r["sepsis"] = int(b.SepsisLabel.max() == 1) if len(b) else 0
    return r


if __name__ == "__main__":
    with Pool(4) as p:
        D = pd.DataFrame(p.map(one, [f for h in "AB" for f in sorted(glob.glob(os.path.join(sys.argv[1], h, "*.psv")))], chunksize=200))
    print(pd.crosstab(D.hospital, D.status)); D = D[D.status == "ok"].drop(columns="status")
    D.to_csv(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "sepsis_first6h.csv.gz"), index=False, float_format="%.5g")
