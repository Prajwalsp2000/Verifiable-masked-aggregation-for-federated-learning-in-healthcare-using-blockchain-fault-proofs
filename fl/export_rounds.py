"""python fl/export_rounds.py pima heart sepsis -> results/rounds_<name>.json
Trains one federation and writes the real updates, aggregates and faulty aggregates for the contract tests."""
import json, os, sys, time
import numpy as np
from data import fed_heart, pima, sepsis, split_and_scale
from train import federated, init
from verifiable import aggregate, aggregate_masked, mask, new_key, root, tdiv, tree, words, words64

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "results")


def faulty(Q, n, g, prev, r):
    big = int(np.argmax(n)); keep = [i for i in range(len(n)) if i != big]
    w = np.array(n); w[big] *= 2
    one = g.copy(); one[r.randint(len(g))] += 1
    return {"dropped_update": aggregate([Q[i] for i in keep], [n[i] for i in keep]),
            "wrong_weights": aggregate(Q, w), "one_parameter_one_unit": one,
            "stale_model": prev, "scaled_model": tdiv(g * 11, 10)}


def faulty_masked(Y, n, g, prev, r):
    big = int(np.argmax(n)); keep = [i for i in range(len(n)) if i != big]; one = g.copy(); one[r.randint(len(g))] += 1
    return {"dropped_update": aggregate_masked([Y[i] for i in keep], [n[i] for i in keep]),
            "wrong_weights": aggregate_masked([*Y, Y[big]], [*n, n[big]]), "one_parameter_one_unit": one,
            "stale_model": prev, "scaled_model": tdiv(g * 11, 10)}


hexes = lambda q, f=words: ["0x" + w.hex() for w in f(q)]
root64 = lambda q: tree(words64(q))[-1][0]
for name in sys.argv[1:]:
    tr, _ = split_and_scale({"heart": fed_heart, "pima": pima, "sepsis": sepsis}[name](), 0)
    n = [len(y) for _, y in tr]; d = tr[0][0].shape[1]; r = np.random.RandomState(0)
    log = []; federated(init(d, 0), tr, log=log)
    prev = np.zeros_like(log[0]["global"]); out = []; t_hash = t_agg = t_mask = 0; corr = []
    keys = [new_key() for _ in n]; publics = [k.public_key() for k in keys]   # agreed with the member list
    for t_round, e in enumerate(log):
        t = time.perf_counter(); roots = [root(q) for q in e["updates"]]; t_hash += time.perf_counter() - t
        t = time.perf_counter(); assert (aggregate(e["updates"], n) == e["global"]).all(); t_agg += time.perf_counter() - t
        t = time.perf_counter()
        Y = [mask(i, q, n[i], keys[i], publics, name.encode() + t_round.to_bytes(4, "big")) for i, q in enumerate(e["updates"])]; t_mask += time.perf_counter() - t
        assert (aggregate_masked(Y, n) == e["global"]).all()                 # hiding the updates changes nothing in the result
        corr += [np.corrcoef(y.astype(float), q)[0, 1] for y, q in zip(Y, e["updates"])]
        masked = {"updates": [hexes(y, words64) for y in Y], "roots": ["0x" + root64(y).hex() for y in Y],
                  "global": hexes(e["global"], words64), "globalRoot": "0x" + root64(e["global"]).hex(),
                  "faulty": {k: hexes(v, words64) for k, v in faulty_masked(Y, n, e["global"], prev, r).items()}}
        out.append({"masked": masked, "updates": [hexes(q) for q in e["updates"]], "roots": ["0x" + x.hex() for x in roots],
                    "global": hexes(e["global"]), "globalRoot": "0x" + root(e["global"]).hex(),
                    "median": hexes(aggregate(e["updates"], n, "median")),
                    "faulty": {k: hexes(v) for k, v in faulty(e["updates"], n, e["global"], prev, r).items()}})
        prev = e["global"]
    json.dump({"samples": n, "params": len(prev), "rounds": out,
               "mask_ms_per_update": 1e3 * t_mask / len(log) / len(n), "max_abs_mask_corr": float(np.max(np.abs(corr))), "mean_mask_corr": float(np.mean(corr)), "hash_ms_per_update": 1e3 * t_hash / len(log) / len(n), "aggregate_ms": 1e3 * t_agg / len(log)},
              open(os.path.join(OUT, f"rounds_{name}.json"), "w"))
    print(name, "params", len(prev), "samples", n)
