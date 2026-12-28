"""Datasets as a list of sites. Fed-Heart uses the four hospitals of the UCI heart disease study."""
import os
import numpy as np
import pandas as pd

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
HEART_COLS = ["age", "sex", "cp", "trestbps", "chol", "fbs", "restecg", "thalach", "exang",
              "oldpeak", "slope", "ca", "thal", "num"]
HEART_SITES = ["cleveland", "hungarian", "switzerland", "va"]
PIMA_COLS = ["Pregnancies", "Glucose", "BloodPressure", "SkinThickness", "Insulin", "BMI",
             "DiabetesPedigreeFunction", "Age", "Outcome"]


def fed_heart():
    """slope, ca and thal are almost entirely missing outside Cleveland, so they are dropped, and
    then incomplete records are dropped (the FLamby Fed-Heart-Disease protocol). Label: num > 0 = disease."""
    sites = []
    for s in HEART_SITES:
        d = pd.read_csv(os.path.join(DATA, f"processed.{s}.data"), header=None, names=HEART_COLS, na_values="?")
        d = d.drop(columns=["slope", "ca", "thal"]).dropna().astype(float)
        X = d.drop(columns="num")
        for v in (2, 3, 4):                       # chest pain type is categorical
            X[f"cp{v}"] = (X["cp"] == v).astype(float)
        X = X.drop(columns="cp")
        sites.append((X.values, (d["num"] > 0).astype(float).values))
    return sites


def pima(n_sites=4, mode="glucose", seed=0):
    """Simulated sites. Zeros in five clinical columns are missing values and become NaN."""
    d = pd.read_csv(os.path.join(DATA, "pima_diabetes.csv"), header=None, names=PIMA_COLS).astype(float)
    d.loc[:, PIMA_COLS[1:6]] = d[PIMA_COLS[1:6]].replace(0, np.nan)
    X, y = d.drop(columns="Outcome").values, d["Outcome"].values
    if mode == "glucose":
        order = np.argsort(np.nan_to_num(X[:, 1], nan=np.nanmean(X[:, 1])), kind="stable")
    else:
        order = np.random.RandomState(seed).permutation(len(X))
    return [(X[i], y[i]) for i in np.array_split(order, n_sites)]


VITALS = ["HR", "O2Sat", "Temp", "SBP", "MAP", "DBP", "Resp"]
LABS = ["BUN", "Calcium", "Creatinine", "Glucose", "Magnesium", "Potassium", "Hct", "Hgb", "WBC", "Platelets"]


def sepsis(by="unit", part="study"):
    """PhysioNet/CinC 2019: two hospitals. Inputs: mean, minimum, maximum and last value of seven vital signs; the
    last value of the ten laboratory tests present in at least 30% of stays at both hospitals, and whether each was
    measured; age, sex and hours between hospital and ICU admission.
    by="unit": the medical and surgical ICU of each hospital (stays with a recorded unit); by="hospital": all stays.
    A fixed 20% of each site (part="tune") was used only to check the number of local steps."""
    d = pd.read_csv(os.path.join(DATA, "sepsis_first6h.csv.gz"))
    X = d[[v + s for v in VITALS for s in ("_mean", "_min", "_max", "")] + LABS + ["Age", "Gender"]].copy()
    X["wait"] = np.log1p((-d["HospAdmTime"]).clip(lower=0))
    for l in LABS:
        X[l + "_measured"] = d[l].notna().astype(float)
    X, y = X.values.astype(float), d["sepsis"].values.astype(float)
    keep = [d.hospital == h for h in "AB"] if by == "hospital" else [(d.hospital == h) & (d[u] == 1) for h in "AB" for u in ("Unit1", "Unit2")]
    out = []
    for k in keep:
        i = np.random.RandomState(2019).permutation(np.where(k)[0]); c = len(i) // 5
        i = np.sort(i[:c] if part == "tune" else i[c:]); out.append((X[i], y[i]))
    return out


def split_and_scale(sites, seed, test=0.2):
    """Per-site split stratified by label. Mean and SD come from per-site sums over training data only,
    so a federation can compute them without sharing records; missing values take the training mean."""
    r = np.random.RandomState(seed)
    tr, te = [], []
    for X, y in sites:
        t = np.zeros(len(y), bool)
        for c in (0, 1):
            i = r.permutation(np.where(y == c)[0])
            t[i[:int(round(test * len(i)))]] = True
        tr.append((X[~t], y[~t])); te.append((X[t], y[t]))
    n = sum((~np.isnan(X)).sum(0) for X, _ in tr)
    m = sum(np.nansum(X, 0) for X, _ in tr) / n
    s = np.sqrt(sum(np.nansum((X - m) ** 2, 0) for X, _ in tr) / n)
    f = lambda X: np.nan_to_num((X - m) / s, nan=0.0)
    return [(f(X), y) for X, y in tr], [(f(X), y) for X, y in te]
