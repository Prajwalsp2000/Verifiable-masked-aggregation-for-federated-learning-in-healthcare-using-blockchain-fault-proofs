// A full 15-round federation on a public (or local) network. Writes results/live_<chainId>.json
//   RPC_URL=... KEYS_FILE=keys.json node scripts/live.js     keys.json: [server, hospital 1, ..., hospital 4], test keys only
// Round 5 is first posted with one parameter wrong by one unit; round 10 is contested once. Hospitals read the
// round back from the chain and recompute it from the update files before they accept, contest or prove.
const e = require("ethers"), fs = require("fs"), path = require("path"), assert = require("assert");
const RES = path.join(__dirname, "..", "..", "results"), WINDOW = 600, FAULT = 5, CONTEST = 10;
const art = (n) => JSON.parse(fs.readFileSync(path.join(__dirname, "..", "build", n + ".json")));
const leaf = (i, w) => e.keccak256(e.concat(["0x00", e.toBeHex(i, 32), w])), node = (a, b) => e.keccak256(e.concat(["0x01", a, b]));
function tree(ws) { const L = [ws.map((w, i) => leaf(i, w))];
  while (L.at(-1).length > 1) { const c = L.at(-1), n = []; for (let i = 0; i < c.length; i += 2) n.push(node(c[i], c[i + 1] ?? c[i])); L.push(n); } return L; }
const record = (P, roots, g) => e.keccak256(e.AbiCoder.defaultAbiCoder().encode(["uint256", "bytes32[]", "bytes32"], [P, roots, g]));
const root = (t) => t.at(-1)[0], proof = (t, i) => t.slice(0, -1).map((l) => { const s = l[i ^ 1] ?? l[i]; i >>= 1; return s; });
const lanes = (w) => [0, 1, 2, 3].map((k) => BigInt("0x" + w.slice(2 + 16 * k, 18 + 16 * k)));
function recompute(updates, n) { const t = n.reduce((a, b) => a + BigInt(b), 0n);
  return updates[0].map((_, i) => "0x" + [0, 1, 2, 3].map((k) => { const s = BigInt.asIntN(64, updates.reduce((a, u) => a + lanes(u[i])[k], 0n));
    return BigInt.asUintN(64, s / t).toString(16).padStart(16, "0"); }).join("")); }

(async () => {
  const provider = new e.JsonRpcProvider(process.env.RPC_URL, undefined, { batchMaxCount: 1, pollingInterval: 1000, cacheTimeout: -1 }), chainId = (await provider.getNetwork()).chainId;
  assert(chainId !== 1n, "refusing to run on Ethereum mainnet");
  const [server, ...H] = JSON.parse(fs.readFileSync(process.env.KEYS_FILE)).map((k) => new e.Wallet(k, provider));
  const D = JSON.parse(fs.readFileSync(path.join(RES, "rounds_heart.json"))), N = H.length, full = (1n << BigInt(N)) - 1n; assert.equal(N, D.samples.length);
  const out = { chainId: String(chainId), startedAt: new Date().toISOString(), windowSeconds: WINDOW, server: server.address, hospitals: H.map((h) => h.address), txs: [] };
  // Public nodes are load balanced and can lag by a block, so nonces are counted here and calls are repeated.
  const nonces = {}, call = async (w, req) => { const t = { ...await req, from: w.address }, g = await until(() => provider.estimateGas(t), Boolean);
    nonces[w.address] ??= await provider.getTransactionCount(w.address); return w.sendTransaction({ ...t, gasLimit: g * 5n / 4n, nonce: nonces[w.address]++ }); };
  const until = async (f, ok) => { for (let i = 0; ; i++) { let v; try { v = await f(); if (ok(v)) return v; } catch (x) { if (i > 15) throw x; } assert(i <= 15, "unexpected value " + v); await new Promise((k) => setTimeout(k, 2000)); } };
  const save = () => fs.writeFileSync(path.join(RES, `live_${chainId}.json`), JSON.stringify(out, null, 1));
  const send = async (what, round, f) => { const t = Date.now(), tx = await f(), rc = await tx.wait(1), b = await until(() => provider.getBlock(rc.blockNumber), Boolean); assert.equal(rc.status, 1);
    out.txs.push({ what, round, hash: rc.hash, block: rc.blockNumber, time: b.timestamp, gas: Number(rc.gasUsed), gasPriceWei: String(rc.gasPrice), seconds: (Date.now() - t) / 1000 });
    save(); console.log(what, round ?? "", rc.hash, Number(rc.gasUsed), ((Date.now() - t) / 1000).toFixed(1) + "s"); return rc; };

  const fee = (await provider.getFeeData()).maxFeePerGas, need = fee * 220000000n, have = await provider.getBalance(server.address);
  console.log("chain", String(chainId), "balance", e.formatEther(have), "needed at most", e.formatEther(need)); assert(have > need, "not enough test ETH");
  for (const i of [0, 1, 2, 3]) if (await provider.getBalance(H[i].address) < fee * 20000000n) await send("fund hospital " + (i + 1), null, () => call(server, { to: H[i].address, value: fee * 40000000n }));
  const deploy = async (name, ...a) => { const x = art(name), rc = await send("deploy " + name, null, async () => call(server, new e.ContractFactory(x.abi, x.bytecode, server).getDeployTransaction(...a)));
    return new e.Contract(rc.contractAddress, x.abi, provider); };
  const c = await deploy("VerifiableRounds", H.map((h) => h.address), D.samples, 2, WINDOW);
  out.contract = await c.getAddress(); let prev = e.ZeroHash;

  // What each hospital does on its own: read the round from the chain, check the files, recompute.
  const check = async (h, rc, r, files, served) => {
    const ev = rc.logs.map((l) => c.interface.parseLog(l)).find((l) => l?.name === "Posted"), T = files.map(tree);
    assert.deepEqual([...ev.args.roots], T.map(root)); assert.equal(root(tree(served)), ev.args.globalRoot);
    const mine = recompute(files, D.samples), at = mine.findIndex((w, i) => w !== served[i]);
    return at < 0 ? null : [r, at, ev.args.participants, [...ev.args.roots], ev.args.globalRoot, files.map((u) => u[at]), T.map((t) => proof(t, at)), served[at], proof(tree(served), at)]; };

  for (let r = 0; r < D.rounds.length; r++) {
    const R = D.rounds[r].masked, roots = R.updates.map((u) => root(tree(u))), G = root(tree(R.global)); assert.deepEqual(roots, R.roots);
    const sigs = H.map((h, i) => { const s = h.signingKey.sign(e.solidityPackedKeccak256(["uint256", "address", "uint256", "bytes32", "bytes32"], [chainId, out.contract, r, prev, roots[i]])); return { r: s.r, s: s.s, v: s.v }; });
    if (r === FAULT) { const bad = R.faulty.one_parameter_one_unit, rc = await send("post a faulty round", r, () => call(server, c.postRound.populateTransaction(r, full, roots, sigs, root(tree(bad)))));
      const found = await Promise.all(H.map((h) => check(h, rc, r, R.updates, bad))); assert(found.every(Boolean)); out.faultFoundBy = found.length;
      await send("prove the fault", r, () => call(H[0], c.proveFraud.populateTransaction(...found[0]))); await until(() => c.next(), (v) => v === BigInt(r)); }
    if (r === CONTEST) { await send("post", r, () => call(server, c.postRound.populateTransaction(r, full, roots, sigs, G))); await send("contest", r, () => call(H[1], c.contest.populateTransaction(r))); await until(() => c.next(), (v) => v === BigInt(r)); }
    const rc = await send(r === FAULT || r === CONTEST ? "post again" : "post", r, () => call(server, c.postRound.populateTransaction(r, full, roots, sigs, G)));
    const found = await Promise.all(H.map((h) => check(h, rc, r, R.updates, R.global))); assert(found.every((x) => x === null));
    if (r === 0) { const T = R.updates.map(tree); let refused = false; await until(() => c.next(), (v) => v === 1n);      // a false accusation, simulated against the live contract
      try { await c.connect(H[0]).proveFraud.staticCall(0, 0, full, roots, G, R.updates.map((u) => u[0]), T.map((t) => proof(t, 0)), R.global[0], proof(tree(R.global), 0)); } catch (x) { refused = /aggregate is correct/.test(x.message); }
      assert(refused); out.falseAccusationRefused = true; }
    prev = record(full, roots, G);
  }
  // The two hash registries, same hospitals and rounds, for the price of the same service under this network's rules
  const cid = () => "Qm" + e.hexlify(e.randomBytes(32)).slice(2, 46), h32 = () => e.hexlify(e.randomBytes(32));
  for (const name of ["FederatedLearningRegistry", "DirectLog"]) {
    const o = name[0] === "F", x = await deploy(name), say = (k) => name + ": " + k;
    for (const h of H) await send(say("authorize"), null, () => call(server, x.authorizeHospital.populateTransaction(h.address)));
    for (let r = 1; r <= 15; r++) {
      await Promise.all(H.map((h) => send(say("submit"), r, () => call(h, o ? x.submitModelUpdate.populateTransaction(r, cid()) : x.submit.populateTransaction(r, h32())))));
      await send(say("finalize"), r, () => call(server, x.finalizeRound.populateTransaction(r, o ? cid() : h32()))); }
  }
  if (chainId === 31337n) { await provider.send("evm_increaseTime", [WINDOW + 1]); await provider.send("evm_mine", []); }
  const last = Number((await until(() => c.rounds(14), (v) => v.deadline > 0n)).deadline);
  while ((await provider.getBlock("latest")).timestamp <= last) await new Promise((k) => setTimeout(k, 10000));
  for (let r = 0; r < 15; r++) await until(() => c.accepted(r), Boolean);
  out.accepted = 15; out.finishedAt = new Date().toISOString(); save(); console.log("all 15 rounds accepted; contract", out.contract);
  process.exit(0);
})().catch((x) => { console.error(x); process.exit(1); });
