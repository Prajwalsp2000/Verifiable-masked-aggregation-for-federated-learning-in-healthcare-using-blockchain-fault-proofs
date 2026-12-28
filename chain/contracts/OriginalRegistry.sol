// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

/**
 * FederatedLearningRegistry
 * ===========================
 * Extends the access-control + IPFS-hash-anchoring pattern from the
 * MedicalDataSharing contract (Prajwal's prior mini project) to coordinate
 * a blockchain-secured federated learning round between hospital nodes.
 *
 * Responsibilities:
 *  1. Authorize which hospital addresses may participate (like grantAccess/
 *     revokeAccess in the original contract).
 *  2. Log each hospital's local model update as an IPFS hash anchor per
 *     round (like uploadRecord), so weight files themselves stay off-chain
 *     (gas-expensive to store) but their integrity is verifiable on-chain.
 *  3. Mark a round as aggregated once the coordinator has combined all
 *     submitted updates (FedAvg happens off-chain in Python/Flower; the
 *     contract only proves WHAT was submitted and WHEN, not the computation
 *     itself).
 *
 * This is the artifact whose gas cost we measure for the paper's headline
 * "lightweight, gas-efficient" contribution.
 */
contract FederatedLearningRegistry {
    struct ModelUpdate {
        string ipfsHash;      // off-chain location of the hospital's local weight update
        uint256 round;
        uint256 timestamp;
        address hospital;
    }

    address public coordinator;                          // e.g. the research server / aggregator
    mapping(address => bool) public authorizedHospitals;  // hospital => allowed to participate
    mapping(uint256 => ModelUpdate[]) private roundUpdates; // round => all submitted updates
    mapping(uint256 => bool) public roundAggregated;       // round => has coordinator finalized it
    mapping(uint256 => string) public globalModelHash;      // round => IPFS hash of aggregated global model

    uint256 public numAuthorizedHospitals;

    event HospitalAuthorized(address indexed hospital);
    event HospitalRevoked(address indexed hospital);
    event ModelUpdateSubmitted(address indexed hospital, uint256 indexed round, string ipfsHash);
    event RoundAggregated(uint256 indexed round, string globalModelIpfsHash, uint256 numUpdates);

    modifier onlyCoordinator() {
        require(msg.sender == coordinator, "Only coordinator can call this");
        _;
    }

    modifier onlyAuthorizedHospital() {
        require(authorizedHospitals[msg.sender], "Not an authorized hospital node");
        _;
    }

    constructor() {
        coordinator = msg.sender;
    }

    // ---- Authorization (mirrors grantAccess/revokeAccess) ----
    function authorizeHospital(address _hospital) public onlyCoordinator {
        require(!authorizedHospitals[_hospital], "Already authorized");
        authorizedHospitals[_hospital] = true;
        numAuthorizedHospitals += 1;
        emit HospitalAuthorized(_hospital);
    }

    function revokeHospital(address _hospital) public onlyCoordinator {
        require(authorizedHospitals[_hospital], "Not currently authorized");
        authorizedHospitals[_hospital] = false;
        numAuthorizedHospitals -= 1;
        emit HospitalRevoked(_hospital);
    }

    // ---- Model update submission (mirrors uploadRecord) ----
    function submitModelUpdate(uint256 _round, string memory _ipfsHash) public onlyAuthorizedHospital {
        require(!roundAggregated[_round], "Round already aggregated, submissions closed");
        roundUpdates[_round].push(ModelUpdate(_ipfsHash, _round, block.timestamp, msg.sender));
        emit ModelUpdateSubmitted(msg.sender, _round, _ipfsHash);
    }

    // ---- Coordinator finalizes a round after off-chain FedAvg aggregation ----
    function finalizeRound(uint256 _round, string memory _globalModelIpfsHash) public onlyCoordinator {
        require(!roundAggregated[_round], "Round already finalized");
        require(roundUpdates[_round].length > 0, "No updates submitted for this round");
        roundAggregated[_round] = true;
        globalModelHash[_round] = _globalModelIpfsHash;
        emit RoundAggregated(_round, _globalModelIpfsHash, roundUpdates[_round].length);
    }

    // ---- Views ----
    function getRoundUpdates(uint256 _round) public view returns (ModelUpdate[] memory) {
        return roundUpdates[_round];
    }

    function getRoundUpdateCount(uint256 _round) public view returns (uint256) {
        return roundUpdates[_round].length;
    }

    function isAuthorized(address _hospital) public view returns (bool) {
        return authorizedHospitals[_hospital];
    }
}
