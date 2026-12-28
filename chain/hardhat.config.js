require("@nomicfoundation/hardhat-ethers");
module.exports = {
  solidity: { version: "0.8.20", settings: { optimizer: { enabled: true, runs: 200 }, viaIR: true } },
  networks: { hardhat: { accounts: { count: 40 }, blockGasLimit: 60000000 } },
};
