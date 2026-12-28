"""Statistics for the paper -> results/summary.json. Intervals use the Nadeau-Bengio correction for
overlapping training sets (test/train = 0.25)."""
import json, os
import numpy as np
from scipy import stats

R = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "results")
L = lambda n: json.load(open(os.path.join(R, n)))


def compare(a, b, corr=0.25):
    d = np.array(a) - np.array(b); n = len(d); t = stats.t(n - 1)
    se = d.std(ddof=1) * np.sqrt(1 / n + corr)
    tost = lambda m: float(max(t.sf((d.mean() + m) / se), t.cdf((d.mean() - m) / se)))
    return {"diff": float(d.mean()), "ci95": [float(d.mean() + s * t.ppf(.975) * se) for s in (-1, 1)],
            "ci90": [float(d.mean() + s * t.ppf(.95) * se) for s in (-1, 1)],
            "p": float(2 * t.sf(abs(d.mean()) / se)), "tost2": tost(.02), "tost5": tost(.05)}


out = {}
for ds in ("heart", "pima", "pima_iid", "sweep", "sepsis", "sepsis_hospital"):
    r = L(f"accuracy_{ds}.json"); g = lambda k, m="acc": [x[k][m] for x in r]
    out[ds] = {"means": {k: {m: [float(np.mean(g(k, m))), float(np.std(g(k, m), ddof=1))] for m in r[0][k]} for k in r[0] if k != "sites"}}
    pairs = [("8", "3")] if ds == "sweep" else [("fed_mean", b) for b in ("central", "logreg", "local_own", "local_all", "fed_float", "fed_median")]
    out[ds]["pairs"] = {f"{a}-{b}": {m: compare(g(a, m), g(b, m)) for m in ("acc", "auc", "ap")} for a, b in pairs}
    if ds != "sweep":
        out[ds]["sites"] = [{"n_test": x["n_test"], "fed": float(np.mean([q["sites"][i]["fed"] for q in r])), "local": float(np.mean([q["sites"][i]["local"] for q in r])),
                             **({"fed_auc": float(np.mean([q["sites"][i]["fed_auc"] for q in r])), "local_auc": float(np.mean([q["sites"][i]["local_auc"] for q in r])),
                                 "cmp_auc": compare([q["sites"][i]["fed_auc"] for q in r], [q["sites"][i]["local_auc"] for q in r])} if ds.startswith("sepsis") else {}),
                             **{"cmp": compare([q["sites"][i]["fed"] for q in r], [q["sites"][i]["local"] for q in r])}} for i, x in enumerate(r[0]["sites"])]
for ds in ("sepsis", "sepsis_hospital"):          # mean over sites of the AUC within each site
    r = L(f"accuracy_{ds}.json"); out[ds]["own"] = compare(*([x["own_auc_" + k]["auc"] for x in r] for k in ("fed", "local")))
json.dump(out, open(os.path.join(R, "summary.json"), "w"), indent=1)
for ds in out:
    print(ds)
    for k, v in out[ds]["pairs"].items():
        for m, c in v.items(): print(f"  {k:22}{m} {100*c['diff']:+.1f} [{100*c['ci95'][0]:+.1f},{100*c['ci95'][1]:+.1f}] p={c['p']:.3f} tost2={c['tost2']:.3f} tost5={c['tost5']:.4f}")
    for s in out[ds].get("sites", []): print("  site", s["n_test"], round(s["fed"], 3), round(s["local"], 3), f"{100*s['cmp']['diff']:+.1f} [{100*s['cmp']['ci95'][0]:+.1f},{100*s['cmp']['ci95'][1]:+.1f}]")
