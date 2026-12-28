# Checkable aggregation for small hospital federations

Code, data, contracts and results for the revised paper. The first version of the project is unchanged elsewhere.

| Path | Contents |
|---|---|
| `fl/` | Data loading, training, exact and masked aggregation, statistics and figures |
| `chain/contracts/VerifiableRounds.sol` | The new contract: signed rounds, contests and fault proofs |
| `chain/contracts/OriginalRegistry.sol`, `DirectLog.sol` | The two registries used for comparison |
| `chain/scripts/run_all.js`, `evaluate.js` | Fault, rejection and gas tests on a local network |
| `chain/scripts/live.js` | The public run: 15 rounds with one fault and one contest, and both registries |
| `results/live_11155111.json` | Contract address and every transaction of the run on Sepolia |
| `data/` | Pima, the four UCI heart disease files as downloaded, and one row per stay from PhysioNet/CinC 2019 (Open Database License; made by `fl/prepare_sepsis.py`) |
| `results/` | Every number in the paper |

## Run

```
pip install -r requirements.txt
python fl/tune_steps.py
OMP_NUM_THREADS=1 python fl/run_accuracy.py   # 50 splits; about 3 minutes on 4 cores
python fl/export_rounds.py pima heart sepsis
python fl/analyse.py
cd chain && npm install && npm run evaluate && cd ..     # about 6 minutes
python fl/figures.py
```

## Public test network

```
cd chain && RPC_URL=<node address> KEYS_FILE=keys.json node scripts/live.js
```

`keys.json` holds five private keys (server, then four hospitals) of wallets used only for testing. Never use a
wallet that holds real funds. The server wallet needs a little free test ETH. The script refuses to run on
Ethereum's main network. Running `export_rounds.py` again draws new masks, so roots differ from the published run
while the models stay the same; `results/rounds_heart.json` holds the files of the published run.

The contract is a research prototype and has not had a security audit.

## Licences

The code is under the MIT License. The files in `data/` keep the terms of their sources: the UCI Heart Disease
collection (CC BY 4.0), the Pima diabetes data (public), and the PhysioNet/Computing in Cardiology Challenge 2019
data (Open Database License; `sepsis_first6h.csv.gz` is a derived database under the same licence).
