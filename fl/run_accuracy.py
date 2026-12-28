"""python fl/run_accuracy.py [pima|pima_iid|sweep|heart|sepsis|sepsis_hospital] -> results/accuracy_<name>.json"""
import json, os, sys
from multiprocessing import Pool
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, balanced_accuracy_score, f1_score, roc_auc_score
from data import fed_heart, pima, sepsis, split_and_scale
from train import ROUNDS, STEPS, federated, fit, init, predict

SEEDS = range(50)
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "results")


def met(p, y):
    q = p > .5
    return {"acc": float((q == y).mean()), "bacc": float(balanced_accuracy_score(y, q)),
            "f1": float(f1_score(y, q, zero_division=0)), "auc": float(roc_auc_score(y, p)), "ap": float(average_precision_score(y, p))}


def one(a):
    name, seed = a
    out = {}
    if name == "sweep":
        for k in (3, 4, 6, 8):
            tr, te = split_and_scale(pima(k), seed)
            X, y = (np.concatenate(z) for z in zip(*te))
            out[str(k)] = met(predict(federated(init(X.shape[1], seed), tr), X), y)
        return out
    sites = sepsis("hospital" if name == "sepsis_hospital" else "unit") if name.startswith("sepsis") else fed_heart() if name == "heart" else pima(4, "iid" if name == "pima_iid" else "glucose", seed)
    tr, te = split_and_scale(sites, seed)
    X, y = (np.concatenate(z) for z in zip(*te))
    A, b = (np.concatenate(z) for z in zip(*tr))
    v = init(A.shape[1], seed)
    M = {"central": fit(v, A, b, ROUNDS * STEPS),
         "fed_float": federated(v, tr, exact=False),
         "fed_mean": federated(v, tr),
         "fed_median": federated(v, tr, "median")}
    big = int(np.argmax([len(t[1]) for t in tr]))
    M["atk_mean"] = federated(v, tr, attack=big)
    M["atk_median"] = federated(v, tr, "median", attack=big)
    P = {k: predict(m, X) for k, m in M.items()}
    P["logreg"] = LogisticRegression(max_iter=1000).fit(A, b).predict_proba(X)[:, 1]
    L = [fit(v, Xi, yi, ROUNDS * STEPS) for Xi, yi in tr]
    out = {k: met(p, y) for k, p in P.items()}
    # local only: the hospital's own model on its own test patients, pooled over hospitals
    out["local_own"] = met(np.concatenate([predict(l, t[0]) for l, t in zip(L, te)]), y)
    # and the average hospital's model on everyone's test patients
    z = [met(predict(l, X), y) for l in L]
    out["local_all"] = {m: float(np.mean([q[m] for q in z])) for m in z[0]}
    out["sites"] = [{"n_test": len(t[1]), "fed": float(((predict(M["fed_mean"], t[0]) > .5) == t[1]).mean()),
                     "local": float(((predict(l, t[0]) > .5) == t[1]).mean())} for l, t in zip(L, te)]
    for s, l, t in zip(out["sites"], L, te):      # ranking within one hospital, where both outcomes are present
        if 0 < t[1].sum() < len(t[1]):
            s["fed_auc"], s["local_auc"] = (float(roc_auc_score(t[1], predict(m, t[0]))) for m in (M["fed_mean"], l))
    if name.startswith("sepsis"):
        for k in ("fed", "local"):
            out["own_auc_" + k] = {"auc": float(np.mean([s[k + "_auc"] for s in out["sites"]]))}
    return out


if __name__ == "__main__":
    for name in sys.argv[1:] or ["pima", "pima_iid", "sweep", "heart", "sepsis", "sepsis_hospital"]:
        with Pool(4) as p:
            R = p.map(one, [(name, s) for s in SEEDS])
        json.dump(R, open(os.path.join(OUT, f"accuracy_{name}.json"), "w"))
        for k in R[0]:
            if k != "sites":
                print(f"{name:9}{k:11}", "  ".join(f"{m} {np.mean([r[k][m] for r in R]):.4f}±{np.std([r[k][m] for r in R], ddof=1):.4f}" for m in R[0][k]))
