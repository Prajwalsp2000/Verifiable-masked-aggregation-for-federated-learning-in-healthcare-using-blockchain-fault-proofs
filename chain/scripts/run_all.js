// Runs the four parts of evaluate.js at the same time and merges them into results/chain.json
const { spawn } = require("child_process"), fs = require("fs"), path = require("path");
const RES = path.join(__dirname, "..", "..", "results"), parts = ["pima", "heart", "sepsis", "costs"], f = (p) => path.join(RES, `chain_${p}.json`);
const run = (p) => new Promise((ok, no) => spawn("npx", ["hardhat", "run", "scripts/evaluate.js", "--no-compile"],
  { cwd: path.join(__dirname, ".."), env: { ...process.env, PART: p }, stdio: "inherit" }).on("exit", (c) => (c ? no(Error(`${p} failed`)) : ok())));
Promise.all(parts.map(run)).then(() => {
  const out = Object.assign({}, ...parts.map((p) => JSON.parse(fs.readFileSync(f(p))))); parts.forEach((p) => fs.unlinkSync(f(p)));
  fs.writeFileSync(path.join(RES, "chain.json"), JSON.stringify(out, null, 1));
  const mean = (a) => Math.round(a.reduce((x, y) => x + y, 0) / a.length);
  for (const n of ["pima", "heart", "sepsis", "heart_open"]) console.log(n, "deploy", out[n].deploy, "post", mean(out[n].post), "total", out[n].total, "false", out[n].falseClaimsRejected, Object.entries(out[n].fraud).map(([k, v]) => `${k} ${v.length}/${out[n].attempts[k]} ${mean(v)}`).join(", "));
  console.log("median", out.median.fraud.length, mean(out.median.fraud), "contest", out.contestGas, out.rejected);
  console.table(out.scale.map((r) => ({ N: r.N, orig: r.OriginalRegistry.total, direct: r.DirectLog.total, ours: r.VerifiableRounds.total, perRound: Math.round(r.VerifiableRounds.rounds / 15), dispute: r.VerifiableRounds.dispute })));
  console.table(out.size); console.log(out.signedLog);
}).catch((x) => { console.error(x); process.exit(1); });
