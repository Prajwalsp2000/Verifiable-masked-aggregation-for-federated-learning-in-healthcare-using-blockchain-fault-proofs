// Runs the contracts on Hardhat with the updates exported from training. PART selects a dataset
// or the cost tables; scripts/run_all.js runs every part at once and writes results/chain.json
const hre = require("hardhat"), fs = require("fs"), path = require("path"), assert = require("assert");
const e = hre.ethers, RES = path.join(__dirname, "..", "..", "results");
const art = (n) => JSON.parse(fs.readFileSync(path.join(__dirname, "..", "build", n + ".json")));
const gas = async (p) => Number((await (await p).wait()).gasUsed);
const WINDOW = 86400;
const leaf = (i, w) => e.keccak256(e.concat(["0x00", e.toBeHex(i, 32), w]));
const node = (a, b) => e.keccak256(e.concat(["0x01", a, b]));
function tree(ws) { const L = [ws.map((w, i) => leaf(i, w))];
  while (L.at(-1).length > 1) { const c = L.at(-1), n = []; for (let i = 0; i < c.length; i += 2) n.push(node(c[i], c[i + 1] ?? c[i])); L.push(n); } return L; }
const root = (t) => t.at(-1)[0];
const record = (P, roots, g) => e.keccak256(e.AbiCoder.defaultAbiCoder().encode(["uint256", "bytes32[]", "bytes32"], [P, roots, g]));   // what the contract stores for a round
const proof = (t, i) => t.slice(0, -1).map((l) => { const s = l[i ^ 1] ?? l[i]; i >>= 1; return s; });
async function deploy(name, s, ...a) { const c = await new e.ContractFactory(art(name).abi, art(name).bytecode, s).deploy(...a);
  return [c, Number((await c.deploymentTransaction().wait()).gasUsed)]; }
async function sign(c, r, prev, H, roots) { const chain = (await e.provider.getNetwork()).chainId, at = await c.getAddress();
  return H.map((h, i) => { const d = e.solidityPackedKeccak256(["uint256", "address", "uint256", "bytes32", "bytes32"], [chain, at, r, prev, roots[i]]);
    const s = h.signingKey.sign(d); return { r: s.r, s: s.s, v: s.v }; }); }
const fails = async (p, msg) => { try { await (await p()).wait(); } catch (x) { assert(x.message.includes(msg), x.message); return true; } throw Error("accepted: " + msg); };

(async () => {
  const S = await e.getSigners(), server = S[0], out = {};
  const phrase = e.Mnemonic.fromPhrase("test test test test test test test test test test test junk");
  const wallet = (i) => e.HDNodeWallet.fromMnemonic(phrase, `m/44'/60'/0'/0/${i}`);
  const W = [...Array(33).keys()].slice(1).map(wallet), full = (n) => (1n << BigInt(n)) - 1n;
  const part = process.env.PART, names = part === "costs" ? [] : [part];
  // Rule 2 hides the updates (four 64-bit lanes to a word); rules 0 and 1 are the open mean and median (eight 32-bit).
  const runs = part === "heart" ? [["heart", 2], ["heart", 0]] : names.map((n) => [n, 2]);

  // 1. Real training runs: post every round, reject false accusations, prove every fault.
  for (const [name, rule] of runs) {
    const D = JSON.parse(fs.readFileSync(path.join(RES, `rounds_${name}.json`))), N = D.samples.length, H = W.slice(0, N);
    const [c, dep] = await deploy("VerifiableRounds", server, H.map((h) => h.address), D.samples, rule, WINDOW);
    let prev = e.ZeroHash; const post = [], fraud = {}, att = {}, fixed = []; let falseClaims = 0;
    for (let r = 0; r < D.rounds.length; r++) {
      const R = rule === 2 ? D.rounds[r].masked : D.rounds[r], T = R.updates.map(tree), roots = T.map(root), G = tree(R.global);
      assert.deepEqual(roots, R.roots); assert.equal(root(G), R.globalRoot);           // Python and JS agree
      const sigs = await sign(c, r, prev, H, roots), P = full(N);
      for (const [k, bad] of Object.entries(R.faulty)) {
        const B = tree(bad), at = bad.findIndex((w, i) => w !== R.global[i]);
        fraud[k] ??= []; att[k] = (att[k] || 0) + 1; if (at < 0) continue;
        const snap = await e.provider.send("evm_snapshot", []);
        await (await c.postRound(r, P, roots, sigs, root(B))).wait();
        fraud[k].push(await gas(c.connect(S[1 + (r % N)]).proveFraud(r, at, P, roots, root(B), R.updates.map((u) => u[at]), T.map((t) => proof(t, at)), bad[at], proof(B, at))));
        assert.equal((await c.rounds(r)).status, 3n);
        await fails(() => c.postRound(r + 1, P, roots, sigs, root(B)), "round");
        fixed.push(await gas(c.postRound(r, P, roots, sigs, root(G)))); assert.equal((await c.rounds(r)).status, 1n);   // same signatures, corrected model
        await e.provider.send("evm_revert", [snap]);
      }
      post.push(await gas(c.postRound(r, P, roots, sigs, root(G))));
      for (let i = 0; i < R.global.length; i++) {
        await fails(() => c.connect(S[1]).proveFraud.staticCall(r, i, P, roots, root(G), R.updates.map((u) => u[i]), T.map((t) => proof(t, i)), R.global[i], proof(G, i)).then(() => ({ wait() {} })), "aggregate is correct"); falseClaims++; }
      prev = record(P, roots, root(G));
    }
    out[rule ? name : name + "_open"] = { hospitals: N, params: D.params, words: (rule ? D.rounds[0].masked : D.rounds[0]).global.length, deploy: dep, post, total: dep + post.reduce((a, b) => a + b), attempts: att, fraud, repost: fixed, falseClaimsRejected: falseClaims };
    if (name === "heart" && rule === 2) { // median rule: honest result stands, one altered unit is proven
      const [m] = await deploy("VerifiableRounds", server, H.map((h) => h.address), D.samples, 1, WINDOW); const med = []; prev = e.ZeroHash;
      for (let r = 0; r < D.rounds.length; r++) { const R = D.rounds[r], T = R.updates.map(tree), roots = T.map(root), P = full(N), sigs = await sign(m, r, prev, H, roots);
        const bad = [...R.median], at = r % bad.length; bad[at] = e.toBeHex(BigInt(bad[at]) ^ (1n << 224n), 32); const B = tree(bad), G = tree(R.median);
        const snap = await e.provider.send("evm_snapshot", []); await (await m.postRound(r, P, roots, sigs, root(B))).wait();
        med.push(await gas(m.connect(S[1]).proveFraud(r, at, P, roots, root(B), R.updates.map((u) => u[at]), T.map((t) => proof(t, at)), bad[at], proof(B, at)))); await e.provider.send("evm_revert", [snap]);
        await (await m.postRound(r, P, roots, sigs, root(G))).wait();
        for (let i = 0; i < R.median.length; i++) await fails(() => m.connect(S[1]).proveFraud.staticCall(r, i, P, roots, root(G), R.updates.map((u) => u[i]), T.map((t) => proof(t, i)), R.median[i], proof(G, i)).then(() => ({ wait() {} })), "aggregate is correct");
        prev = record(P, roots, root(G)); }
      out.median = { fraud: med };
      // 2. Submissions the first version of the contract accepted
      const R = D.rounds[0].masked, roots = R.roots, P = full(N), g = R.globalRoot, z = e.ZeroHash; const [v] = await deploy("VerifiableRounds", server, H.map((h) => h.address), D.samples, 2, WINDOW);
      const ok = await sign(v, 0, z, H, roots), out2 = await sign(v, 0, z, [W[9], ...H.slice(1)], roots);
      const T = {};
      T["outsider signature"] = await fails(() => v.postRound(0, P, roots, out2, g), "signature");
      T["one hospital signs for another"] = await fails(() => v.postRound(0, P, roots, [ok[1], ok[1], ok[2], ok[3]], g), "signature");
      T["root changed after signing"] = await fails(() => v.postRound(0, P, [g, ...roots.slice(1)], ok, g), "signature");
      T["hospital counted without a submission"] = await fails(() => v.postRound(0, P, roots.slice(1), ok.slice(1), g), "signature");
      T["masked round with a hospital missing"] = await fails(() => v.postRound(0, 7n, roots.slice(0, 3), ok.slice(0, 3), g), "all");
      T["posted by someone else"] = await fails(() => v.connect(S[1]).postRound(0, P, roots, ok, g), "coordinator");
      await (await v.postRound(0, P, roots, ok, g)).wait();
      T["round posted twice"] = await fails(() => v.postRound(0, P, roots, ok, g), "round");
      T["old signatures replayed in the next round"] = await fails(() => v.postRound(1, P, roots, ok, g), "signature");
      T["outsider contests"] = await fails(() => v.connect(S[20]).contest(0), "hospital");
      { const Ts = R.updates.map(tree), G = tree(R.global), other = "0x" + "11".repeat(32);
        T["fault proof against another global root"] = await fails(() => v.connect(S[1]).proveFraud(0, 0, P, roots, other, R.updates.map((u) => u[0]), Ts.map((t) => proof(t, 0)), R.global[0], proof(G, 0)), "roots"); }
      const snap = await e.provider.send("evm_snapshot", []); out.contestGas = await gas(v.connect(S[1]).contest(0));
      T["next round after a contested one"] = await fails(() => v.postRound(1, P, roots, ok, g), "round"); await (await v.postRound(0, P, roots, ok, g)).wait(); await e.provider.send("evm_revert", [snap]);
      { // a fault proven after later rounds were posted cancels them; the run resumes from the corrected round
        const s2 = await e.provider.send("evm_snapshot", []), U = D.rounds.map((x) => x.masked), Ts = U.map((x) => x.updates.map(tree)), bad = [...U[0].global]; bad[0] = e.toBeHex(BigInt(bad[0]) ^ 1n, 32);
        const [q] = await deploy("VerifiableRounds", server, H.map((h) => h.address), D.samples, 2, WINDOW), B = tree(bad); let pr = z;
        for (const r of [0, 1, 2]) { const gr = r ? U[r].globalRoot : root(B); await (await q.postRound(r, P, U[r].roots, await sign(q, r, pr, H, U[r].roots), gr)).wait(); pr = record(P, U[r].roots, gr); }
        await (await q.connect(S[2]).proveFraud(0, 0, P, U[0].roots, root(B), U[0].updates.map((u) => u[0]), Ts[0].map((t) => proof(t, 0)), bad[0], proof(B, 0))).wait();
        assert.equal(await q.next(), 0n); await e.provider.send("evm_increaseTime", [WINDOW + 1]); await e.provider.send("evm_mine", []);
        for (const r of [0, 1, 2]) assert(!(await q.accepted(r))); pr = z;
        for (const r of [0, 1]) { await (await q.postRound(r, P, U[r].roots, await sign(q, r, pr, H, U[r].roots), U[r].globalRoot)).wait(); pr = record(P, U[r].roots, U[r].globalRoot); }
        await e.provider.send("evm_increaseTime", [WINDOW + 1]); await e.provider.send("evm_mine", []); assert(await q.accepted(1)); assert(!(await q.accepted(2)));
        out.lateFaultCancelsLaterRounds = true; await e.provider.send("evm_revert", [s2]); }
      await e.provider.send("evm_increaseTime", [WINDOW + 1]); await e.provider.send("evm_mine", []);
      T["contest after the window"] = await fails(() => v.connect(S[1]).contest(0), "closed"); assert(await v.accepted(0)); out.rejected = T;
    }
  }

  if (part !== "costs") { fs.writeFileSync(path.join(RES, `chain_${part}.json`), JSON.stringify(out)); console.log(part, "passed"); return; }

  // 3. Cost against number of hospitals, 15 rounds, for the three designs
  out.scale = []; const rnd = () => e.hexlify(e.randomBytes(32)), cid = () => "Qm" + rnd().slice(2, 46);
  for (const N of [3, 4, 6, 8, 16, 32]) {
    const H = W.slice(0, N), row = { N };
    for (const n of ["OriginalRegistry", "DirectLog"]) {
      const real = n === "OriginalRegistry" ? "FederatedLearningRegistry" : n; let [c, t] = await deploy(real, server); const o = n[0] === "O"; let setup = t, rounds = 0;
      for (let i = 0; i < N; i++) setup += await gas(c.authorizeHospital(S[i + 1].address));
      for (let r = 1; r <= 15; r++) { for (let i = 0; i < N; i++) rounds += await gas(o ? c.connect(S[i + 1]).submitModelUpdate(r, cid()) : c.connect(S[i + 1]).submit(r, rnd()));
        rounds += await gas(c.finalizeRound(r, o ? cid() : rnd())); }
      row[n] = { setup, rounds, total: setup + rounds };
    }
    const [c, setup] = await deploy("VerifiableRounds", server, H.map((h) => h.address), H.map(() => 100), 2, WINDOW); let prev = e.ZeroHash, rounds = 0, dispute;
    for (let r = 0; r < 15; r++) { const ws = H.map(() => [...Array(73)].map(rnd)), T = ws.map(tree), roots = T.map(root), g = [...Array(73)].map(rnd), G = tree(g);
      rounds += await gas(c.postRound(r, full(N), roots, await sign(c, r, prev, H, roots), root(G))); prev = record(full(N), roots, root(G));
      if (r === 14) dispute = await gas(c.connect(S[1]).proveFraud(r, 5, full(N), roots, root(G), ws.map((w) => w[5]), T.map((t) => proof(t, 5)), g[5], proof(G, 5))); }
    row.VerifiableRounds = { setup, rounds, total: setup + rounds, dispute }; out.scale.push(row);
  }

  // 4. Dispute cost against model size, 4 hospitals. Four updates share one tree, which does not change the gas.
  out.size = [];
  for (const params of [289, 10000, 100000, 1000000]) {
    const n = Math.ceil(params / 4), H = W.slice(0, 4), ws = [...Array(n).keys()].map((i) => e.toBeHex(i + 1, 32)); const t0 = performance.now(), T = tree(ws), ms = performance.now() - t0;
    const bad = [...ws]; bad[n >> 1] = e.toBeHex(7, 32); const B = tree(bad), at = n >> 1, roots = Array(4).fill(root(T));
    const [c] = await deploy("VerifiableRounds", server, H.map((h) => h.address), [1, 1, 1, 1], 2, WINDOW);
    const p = await gas(c.postRound(0, 15n, roots, await sign(c, 0, e.ZeroHash, H, roots), root(B)));
    const d = await gas(c.connect(S[1]).proveFraud(0, at, 15n, roots, root(B), Array(4).fill(ws[at]), Array(4).fill(proof(T, at)), bad[at], proof(B, at)));
    out.size.push({ params, words: n, depth: T.length - 1, post: p, dispute: d, tree_ms: Math.round(ms) });
  }

  // 5. The same records without a blockchain: signed, hash-chained entries copied to every hospital
  { const N = 4, H = W.slice(0, N), roots = H.map(rnd), g = rnd(); let head = e.ZeroHash, ts = 0, tv = 0; const K = 50;
    for (let k = 0; k < K; k++) { const m = e.keccak256(e.concat([head, ...roots, g])); let t = performance.now(); const s = [...H, wallet(0)].map((h) => h.signingKey.sign(m)); ts += performance.now() - t;
      t = performance.now(); s.forEach((x, i) => assert.equal(e.recoverAddress(m, x), [...H, wallet(0)][i].address)); tv += performance.now() - t; head = m; }
    out.signedLog = { hospitals: N, bytesPerRound: 32 * (N + 2) + 65 * (N + 1), signMs: ts / K / (N + 1), verifyRoundMs: tv / K }; }
  fs.writeFileSync(path.join(RES, "chain_costs.json"), JSON.stringify(out)); console.log("costs passed");
})().catch((x) => { console.error(x); process.exit(1); });
