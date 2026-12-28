// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;
/// Baseline: the original pattern with fixed-size roots and one submission per hospital per round. No checking.
contract DirectLog {
    address public immutable coordinator;
    mapping(address => bool) public authorized;
    mapping(uint256 => mapping(address => bytes32)) public updates;
    mapping(uint256 => bytes32) public globalRoot;
    event Submitted(address indexed hospital, uint256 indexed round, bytes32 root);
    event Finalized(uint256 indexed round, bytes32 root);
    constructor() { coordinator = msg.sender; }
    function authorizeHospital(address h) external { require(msg.sender == coordinator); authorized[h] = true; }
    function submit(uint256 r, bytes32 root) external {
        require(authorized[msg.sender] && globalRoot[r] == 0 && updates[r][msg.sender] == 0);
        updates[r][msg.sender] = root; emit Submitted(msg.sender, r, root);
    }
    function finalizeRound(uint256 r, bytes32 root) external {
        require(msg.sender == coordinator && globalRoot[r] == 0); globalRoot[r] = root; emit Finalized(r, root);
    }
}
