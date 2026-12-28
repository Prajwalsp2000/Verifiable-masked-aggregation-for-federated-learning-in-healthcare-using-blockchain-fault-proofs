"""Local training and the comparison settings. Every network setting uses the same model, optimizer,
learning rate and number of full-batch gradient steps (rounds x local steps)."""
import numpy as np
import torch
import torch.nn as nn
from verifiable import encode, decode, aggregate

torch.set_num_threads(1)
ROUNDS, STEPS, LR = 15, 5, 0.01


def net(d):
    return nn.Sequential(nn.Linear(d, 16), nn.ReLU(), nn.Linear(16, 8), nn.ReLU(), nn.Linear(8, 1))


def flat(m):
    return torch.cat([p.detach().flatten() for p in m.parameters()]).double().numpy()


def load(m, v):
    torch.nn.utils.vector_to_parameters(torch.tensor(v, dtype=torch.float32), m.parameters())


def init(d, seed):
    torch.manual_seed(seed)
    return flat(net(d))


def fit(v, X, y, steps):
    m = net(X.shape[1]); load(m, v)
    X, y = torch.tensor(X, dtype=torch.float32), torch.tensor(y, dtype=torch.float32)[:, None]
    o, L = torch.optim.Adam(m.parameters(), lr=LR), nn.BCEWithLogitsLoss()
    for _ in range(steps):
        o.zero_grad(); L(m(X), y).backward(); o.step()
    return flat(m)


def predict(v, X):
    m = net(X.shape[1]); load(m, v)
    with torch.no_grad():
        return torch.sigmoid(m(torch.tensor(X, dtype=torch.float32)))[:, 0].numpy()


def federated(v, sites, rule="mean", exact=True, attack=None, log=None, rounds=ROUNDS):
    n = [len(y) for _, y in sites]
    g = encode(v) if exact else v
    for r in range(rounds):
        start = decode(g) if exact else g
        U = [fit(start, X, y, STEPS) for X, y in sites]
        if attack is not None:                    # one hospital reverses and amplifies its change
            U[attack] = start - 5 * (U[attack] - start)
        if exact:
            Q = [encode(u) for u in U]
            g = aggregate(Q, n, rule)
            if log is not None:
                log.append({"updates": Q, "global": g})
        else:
            g = np.average(U, axis=0, weights=n)
    return decode(g) if exact else g
