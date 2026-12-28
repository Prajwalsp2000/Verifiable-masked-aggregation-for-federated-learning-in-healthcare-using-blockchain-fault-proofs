// Compiles with the solc npm package, so no compiler download is needed. OriginalRegistry is built with the
// optimizer off, as in the first version of the project; everything else with it on.
const fs = require("fs"), path = require("path"), solc = require("solc");
const dir = path.join(__dirname, "..", "contracts"), out = path.join(__dirname, "..", "build");
fs.mkdirSync(out, { recursive: true });
for (const f of fs.readdirSync(dir)) {
  const old = f.startsWith("Original");
  const r = JSON.parse(solc.compile(JSON.stringify({ language: "Solidity", sources: { [f]: { content: fs.readFileSync(path.join(dir, f), "utf8") } },
    settings: { optimizer: { enabled: !old, runs: 200 }, viaIR: !old, outputSelection: { "*": { "*": ["abi", "evm.bytecode.object"] } } } })));
  for (const e of r.errors || []) { console.log(e.formattedMessage); if (e.severity === "error") process.exit(1); }
  for (const [n, c] of Object.entries(r.contracts[f])) {
    fs.writeFileSync(path.join(out, n + ".json"), JSON.stringify({ abi: c.abi, bytecode: "0x" + c.evm.bytecode.object }));
    console.log(n, c.evm.bytecode.object.length / 2, "bytes");
  }
}
