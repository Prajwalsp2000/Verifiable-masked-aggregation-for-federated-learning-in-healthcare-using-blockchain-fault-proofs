"""Checks the training budget for the sepsis data -> results/tune_sepsis.json. Uses only the fixed tuning
20% of each unit, and only the pooled-data network, so the choice cannot favour the federated model."""
import json, os
from multiprocessing import Pool
import numpy as np
from sklearn.metrics import roc_auc_score
from data import sepsis, split_and_scale
from train import ROUNDS, fit, init, predict

STEPS = [1, 2, 3, 5, 10, 20]


def one(seed):
    tr, te = split_and_scale(sepsis(part="tune"), seed, .4)
    X, y = (np.concatenate(z) for z in zip(*te)); A, b = (np.concatenate(z) for z in zip(*tr)); v = init(A.shape[1], seed)
    return [float(roc_auc_score(y, predict(fit(v, A, b, ROUNDS * s), X))) for s in STEPS]


if __name__ == "__main__":
    with Pool(4) as p:
        R = np.array(p.map(one, range(20)))
    out = {str(s): [float(R[:, i].mean()), float(R[:, i].std(ddof=1))] for i, s in enumerate(STEPS)}
    print(out); json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "results", "tune_sepsis.json"), "w"))
