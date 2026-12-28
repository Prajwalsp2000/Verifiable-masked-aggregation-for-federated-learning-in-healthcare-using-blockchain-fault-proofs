"""Draws the paper's figures from results/."""
import json, os
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
B = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
S, C = (json.load(open(os.path.join(B, "results", f))) for f in ("summary.json", "chain.json"))
F = os.path.join(B, "figures"); os.makedirs(F, exist_ok=True)
C1, C2, C3, INK, MUT, GRID = "#257de0", "#00b894", "#f47230", "#0b0b0b", "#52514e", "#e4e3df"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": GRID, "axes.labelcolor": MUT, "xtick.color": MUT,
                     "ytick.color": INK, "axes.spines.top": False, "axes.spines.right": False, "axes.axisbelow": True})
save = lambda n: (plt.savefig(os.path.join(F, n), dpi=300, bbox_inches="tight", facecolor="white"), plt.close())

# 1 protocol
fig, ax = plt.subplots(figsize=(7, 3.5)); ax.set_xlim(-1, 101); ax.set_ylim(0, 52); ax.axis("off")
def box(x, y, w, h, t, sub, c):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=1.2", fc="white", ec=c, lw=1.6))
    ax.text(x + w / 2, y + h - 3, t, ha="center", va="top", fontweight="bold", color=INK, fontsize=9)
    ax.text(x + w / 2, y + h - 7.2, sub, ha="center", va="top", color=MUT, fontsize=6.7, linespacing=1.35)
box(0, 14, 25, 24, "Hospitals", "train on local records\nencode as integers, mask\nsign Merkle root\nrecompute the aggregate", C1)
box(39, 30, 24, 20, "Server", "collects updates\naggregates exactly\nposts one transaction\nper round", C2)
box(39, 1, 24, 18, "File store", "masked updates, global\nmodel (off-chain, readable\nby every hospital)", MUT)
box(77, 14, 23, 24, "Contract", "checks signatures\nstores one hash\nre-aggregates one word\nif challenged", C3)
def arrow(a, b, t, xy, c=MUT, ha="center"):
    ax.annotate("", b, a, arrowprops=dict(arrowstyle="-|>", color=c, lw=1.3, shrinkA=2, shrinkB=2)); ax.text(*xy, t, fontsize=7.8, color=INK, ha=ha, va="center")
arrow((25, 34), (39, 41), "1  signed root", (28.5, 41)); arrow((63, 41), (77, 34), "3  post round", (72, 41.5))
arrow((25, 19), (39, 11), "2  masked update", (26, 9.5)); arrow((51, 30), (51, 19), "4  global model", (52.5, 21.8), ha="left")
ax.annotate("", (77, 25.5), (25, 25.5), arrowprops=dict(arrowstyle="-|>", color=C1, lw=1.3, ls="--", shrinkA=2, shrinkB=2))
ax.text(26.5, 27.3, "5  fault proof", fontsize=7.8, color=INK, ha="left")
save("fig1_protocol.png")

# 2 accuracy
rows = [("central", "Pooled data, same training"), ("logreg", "Pooled data, logistic regression"), ("fed_mean", "Federated, checkable mean"),
        ("fed_median", "Federated, checkable median"), ("local_own", "Own model, own patients"), ("local_all", "Own model, all patients")]
fig, axs = plt.subplots(1, 2, figsize=(7, 2.7), sharey=True)
for ax, (d, t) in zip(axs, (("heart", "Heart disease, four real hospitals"), ("pima", "Diabetes, four simulated sites"))):
    for i, (k, _) in enumerate(rows):
        m, s = (100 * v for v in S[d]["means"][k]["acc"]); c = C1 if k.startswith("fed") else MUT
        ax.plot([m - s, m + s], [i, i], color=c, lw=2, solid_capstyle="round"); ax.plot(m, i, "D" if k.startswith("fed") else "o", ms=7, color=c, mec="white", mew=1.2)
        ax.text(m, i - .32, f"{m:.1f}", ha="center", va="bottom", fontsize=7.8, color=INK)
    ax.set_title(t, fontsize=9, loc="left", color=INK); ax.set_xlim(60, 85); ax.grid(axis="x", color=GRID, lw=.7); ax.set_xlabel("Test accuracy, %"); ax.tick_params(length=0)
axs[0].set_yticks(range(len(rows)), [r[1] for r in rows]); axs[0].set_ylim(5.5, -.8); fig.tight_layout(); save("fig2_accuracy.png")

# 3 per hospital
fig, ax = plt.subplots(figsize=(6, 2.4)); names = ["Cleveland", "Hungary", "Switzerland", "VA Long Beach"]
for i, s in enumerate(S["heart"]["sites"]):
    ax.plot([100 * s["local"], 100 * s["fed"]], [i, i], color=GRID, lw=3, zorder=1)
    ax.plot(100 * s["local"], i, "s", ms=7.5, color=C3, mec="white", mew=1.2, label="Hospital's own model" if not i else None)
    ax.plot(100 * s["fed"], i, "o", ms=8, color=C1, mec="white", mew=1.2, label="Federated model" if not i else None)
ax.set_yticks(range(4), names); ax.set_ylim(3.6, -.6); ax.set_xlim(55, 102); ax.set_xlabel("Accuracy on the hospital's own test patients, %"); ax.grid(axis="x", color=GRID, lw=.7); ax.tick_params(length=0)
ax.legend(frameon=False, ncol=2, loc="lower left", bbox_to_anchor=(0, 1), fontsize=8, labelcolor=INK); save("fig3_hospitals.png")

# 4 gas
fig, axs = plt.subplots(1, 2, figsize=(7, 2.9)); ax = axs[0]; N = [r["N"] for r in C["scale"]]
for k, c, l, m, dy in (("OriginalRegistry", MUT, "Text hashes", "s", 0), ("DirectLog", C3, "32-byte hashes", "^", 0), ("VerifiableRounds", C1, "This work", "o", 0)):
    y = [r[k]["total"] / 1e6 for r in C["scale"]]; ax.plot(N, y, color=c, lw=2, marker=m, ms=6, mec="white", mew=1, label=l); ax.text(33, y[-1], f"{y[-1]:.1f}", va="center", fontsize=8, color=INK)
ax.set_xlabel("Hospitals"); ax.set_ylabel("Total gas, millions"); ax.set_xticks([4, 8, 16, 32]); ax.set_xlim(2, 37); ax.set_ylim(0, 92); ax.set_title("Full 15-round run", fontsize=9, loc="left", color=INK)
ax.legend(frameon=False, fontsize=8, labelcolor=INK, loc="upper left"); ax.grid(axis="y", color=GRID, lw=.7); ax.tick_params(length=0)
ax = axs[1]; x = [r["params"] for r in C["size"]]; y = [r["dispute"] / 1e3 for r in C["size"]]
ax.plot(x, y, color=C1, lw=2, marker="o", ms=7, mec="white", mew=1); [ax.text(a, b + 7, f"{b:.0f}", ha="center", fontsize=8, color=INK) for a, b in zip(x, y)]
ax.set_xscale("log"); ax.set_ylim(0, 200); ax.set_xlim(150, 2e6); ax.set_xlabel("Model parameters"); ax.set_ylabel("Gas, thousands"); ax.set_title("One fault proof, four hospitals", fontsize=9, loc="left", color=INK)
ax.grid(axis="y", color=GRID, lw=.7); ax.tick_params(length=0); fig.tight_layout(); save("fig4_gas.png")
