// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

/// Optimistic, checkable aggregation for a small federation.
/// One transaction per round carries every participating hospital's signed update root and the
/// global model root. Any hospital can recompute the aggregate off-chain; if it is wrong, one
/// 256-bit word is enough for this contract to prove it. Under Mean and Median a word holds eight 32-bit
/// parameters. Under MaskedMean it holds four 64-bit lanes: each hospital adds pairwise random masks to its
/// weighted update, the masks cancel in the sum modulo 2**64, and nobody sees an individual update.
contract VerifiableRounds {
    enum Rule { Mean, Median, MaskedMean }
    enum Status { None, Posted, Contested, Fraud }
    struct Member { address hospital; uint64 samples; }          // samples is the aggregation weight, fixed at deployment
    /// record commits to the participants, their update roots and the global root; the values are in the event log.
    struct Round { bytes32 record; uint64 deadline; Status status; }
    struct Sig { bytes32 r; bytes32 s; uint8 v; }

    address public immutable coordinator;
    Rule public immutable rule;
    uint64 public immutable window;
    Member[] public members;
    mapping(uint256 => Round) public rounds;
    /// The round expected next. A fault or contest at round r moves it back to r, which cancels every later
    /// round and lets the server post round r again.
    uint256 public next;

    event Posted(uint256 indexed round, uint256 participants, bytes32[] roots, bytes32 globalRoot);
    event Contested(uint256 indexed round, address by);
    event FraudProven(uint256 indexed round, address by, uint256 word);

    constructor(address[] memory h, uint256[] memory n, Rule r, uint64 w) {
        require(h.length == n.length && h.length > 1 && h.length <= 256, "members");
        for (uint256 i; i < h.length; ++i) {
            require(h[i] != address(0) && n[i] > 0 && n[i] < 2 ** 64, "member");
            for (uint256 j; j < i; ++j) require(h[j] != h[i], "duplicate");
            members.push(Member(h[i], uint64(n[i])));
        }
        if (r == Rule.MaskedMean) {            // two members could subtract their own update; the sum must fit int64
            uint256 t; for (uint256 i; i < n.length; ++i) t += n[i];
            require(h.length > 2 && t < 2 ** 32, "members");
        }
        coordinator = msg.sender; rule = r; window = w;
    }

    /// participants is a bitmap over `members`; roots and sigs follow its set bits in order. A signature covers the
    /// previous round's record, so signing round r also accepts round r - 1.
    function postRound(uint256 round, uint256 participants, bytes32[] calldata roots, Sig[] calldata sigs, bytes32 globalRoot) external {
        require(msg.sender == coordinator, "coordinator");
        require(round == next && globalRoot != 0, "round");
        require(roots.length == sigs.length && roots.length > 0, "length");
        uint256 k; uint256 N = members.length;
        bytes32 prev = round == 0 ? bytes32(0) : rounds[round - 1].record;
        require(participants >> (N - 1) <= 1, "bitmap");
        for (uint256 i; i < N; ++i) {
            if ((participants >> i) & 1 == 0) continue;
            require(k < roots.length, "count");
            Sig calldata g = sigs[k];
            require(ecrecover(keccak256(abi.encodePacked(block.chainid, address(this), round, prev, roots[k])), g.v, g.r, g.s) == members[i].hospital, "signature");
            ++k;
        }
        require(k == roots.length, "count");
        require(rule != Rule.MaskedMean || k == N, "all");   // masks cancel only when everyone takes part
        rounds[round] = Round(keccak256(abi.encode(participants, roots, globalRoot)), uint64(block.timestamp) + window, Status.Posted);
        next = round + 1;
        emit Posted(round, participants, roots, globalRoot);
    }

    function accepted(uint256 round) public view returns (bool) {
        Round storage r = rounds[round];
        return round < next && r.status == Status.Posted && block.timestamp > r.deadline;
    }

    /// Stops a round for review: the hospital was left out, or could not obtain the files behind a root.
    function contest(uint256 round) external {
        require(isHospital(msg.sender), "hospital");
        Round storage r = rounds[round];
        require(round < next && r.status == Status.Posted && block.timestamp <= r.deadline, "closed");
        r.status = Status.Contested; next = round;
        emit Contested(round, msg.sender);
    }

    /// participants, roots and globalRoot repeat the round's event, which `record` authenticates.
    /// leaves[i] and proofs[i] open word `index` of update i; globalWord and globalProof open the global model.
    function proveFraud(uint256 round, uint256 index, uint256 participants, bytes32[] calldata roots, bytes32 globalRoot,
        uint256[] calldata leaves, bytes32[][] calldata proofs, uint256 globalWord, bytes32[] calldata globalProof) external {
        require(isHospital(msg.sender), "hospital");
        Round storage r = rounds[round];
        require((round < next && r.status == Status.Posted || round == next && r.status == Status.Contested) && block.timestamp <= r.deadline, "closed");
        require(keccak256(abi.encode(participants, roots, globalRoot)) == r.record, "roots");
        require(leaves.length == roots.length && proofs.length == roots.length, "length");
        for (uint256 i; i < roots.length; ++i) require(verify(roots[i], index, leaves[i], proofs[i]), "update proof");
        require(verify(globalRoot, index, globalWord, globalProof), "global proof");
        require(aggregateWord(participants, leaves) != globalWord, "aggregate is correct");
        r.status = Status.Fraud; next = round;
        emit FraudProven(round, msg.sender, index);
    }

    function aggregateWord(uint256 participants, uint256[] calldata leaves) public view returns (uint256 out) {
        if (rule == Rule.MaskedMean) return maskedWord(leaves);
        uint256 k = leaves.length; uint256[] memory w = new uint256[](k); int256 total;
        if (rule == Rule.Mean) {
            uint256 j;
            for (uint256 i; i < members.length; ++i) if ((participants >> i) & 1 == 1) { w[j] = members[i].samples; total += int256(w[j]); ++j; }
        }
        for (uint256 lane; lane < 8; ++lane) {
            uint256 shift = 224 - 32 * lane; int256 a;
            if (rule == Rule.Mean) {
                for (uint256 i; i < k; ++i) a += int256(int32(uint32(leaves[i] >> shift))) * int256(w[i]);
                a /= total;
            } else {
                int256[] memory s = new int256[](k);
                for (uint256 i; i < k; ++i) {
                    int256 x = int256(int32(uint32(leaves[i] >> shift))); uint256 j = i;
                    while (j > 0 && s[j - 1] > x) { s[j] = s[j - 1]; --j; }
                    s[j] = x;
                }
                a = k % 2 == 1 ? s[k / 2] : (s[k / 2 - 1] + s[k / 2]) / 2;
            }
            out |= uint256(uint32(int32(a))) << shift;
        }
    }

    /// Leaves are already weighted by their hospitals, so the lanes are summed modulo 2**64 and divided once.
    function maskedWord(uint256[] calldata leaves) internal view returns (uint256 out) {
        int256 total; for (uint256 i; i < members.length; ++i) total += int256(uint256(members[i].samples));
        for (uint256 shift = 0; shift < 256; shift += 64) {
            uint64 a;
            unchecked { for (uint256 i; i < leaves.length; ++i) a += uint64(leaves[i] >> shift); }
            out |= uint256(uint64(int64(int256(int64(a)) / total))) << shift;
        }
    }

    function verify(bytes32 root, uint256 index, uint256 word, bytes32[] calldata proof) public pure returns (bool) {
        bytes32 h = keccak256(abi.encodePacked(bytes1(0x00), index, word)); uint256 i = index;
        for (uint256 d; d < proof.length; ++d) {
            h = i & 1 == 0 ? keccak256(abi.encodePacked(bytes1(0x01), h, proof[d])) : keccak256(abi.encodePacked(bytes1(0x01), proof[d], h));
            i >>= 1;
        }
        return i == 0 && h == root;
    }

    function isHospital(address a) public view returns (bool) {
        for (uint256 i; i < members.length; ++i) if (members[i].hospital == a) return true;
        return false;
    }
}
