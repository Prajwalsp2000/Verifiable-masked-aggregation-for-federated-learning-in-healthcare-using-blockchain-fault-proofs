"""Exact, recomputable aggregation. Parameters are 32-bit fixed point; eight of them fill one 256-bit
word, and each word is one Merkle leaf. The contract uses the same integer arithmetic and hashing."""
import numpy as np
from Crypto.Cipher import ChaCha20
from Crypto.Hash import SHA256, keccak
from Crypto.Protocol.DH import key_agreement
from Crypto.Protocol.KDF import HKDF
from Crypto.PublicKey import ECC

SCALE = 1 << 16


def H(b):
    return keccak.new(digest_bits=256, data=b).digest()


def encode(v):
    q = np.rint(np.asarray(v, np.float64) * SCALE)
    if np.abs(q).max() >= 2 ** 31:
        raise OverflowError("parameter outside fixed-point range")
    return q.astype(np.int64)


def decode(q):
    return np.asarray(q, np.float64) / SCALE


def tdiv(a, b):                                   # Solidity signed division truncates towards zero
    return np.sign(a) * (np.abs(a) // b)


def aggregate(Q, n, rule="mean"):
    Q = np.asarray(Q, np.int64)
    if rule == "mean":
        n = np.asarray(n, np.int64)
        return tdiv((Q * n[:, None]).sum(0), n.sum())
    S = np.sort(Q, 0); k = len(S)
    return S[k // 2] if k % 2 else tdiv(S[k // 2 - 1] + S[k // 2], 2)


def words(q):
    p = np.zeros(-(-len(q) // 8) * 8, ">i4"); p[:len(q)] = q
    b = p.tobytes()
    return [b[i:i + 32] for i in range(0, len(b), 32)]


def tree(ws):
    lv = [[H(b"\x00" + i.to_bytes(32, "big") + w) for i, w in enumerate(ws)]]
    while len(lv[-1]) > 1:
        c = lv[-1] + ([lv[-1][-1]] if len(lv[-1]) % 2 else [])
        lv.append([H(b"\x01" + c[i] + c[i + 1]) for i in range(0, len(c), 2)])
    return lv


def root(q):
    return tree(words(q))[-1][0]


# Masked mean: 64-bit lanes, four to a word. Hospital i publishes n_i * u_i plus masks that cancel in the sum.
def words64(q):
    p = np.zeros(-(-len(q) // 4) * 4, ">u8"); p[:len(q)] = np.asarray(q).astype(np.uint64)
    b = p.tobytes()
    return [b[i:i + 32] for i in range(0, len(b), 32)]


def new_key():
    return ECC.generate(curve="Curve25519")


def pair_mask(own, other_public, context, size):
    """The same stream for both members of a pair. context names the chain, contract, round and both members."""
    k = key_agreement(static_priv=own, static_pub=other_public, kdf=lambda z: HKDF(z, 32, b"", SHA256, context=context))
    return np.frombuffer(ChaCha20.new(key=k, nonce=bytes(12)).encrypt(bytes(8 * size)), "<u8")


def mask(i, q, n_i, key, publics, tag):
    """tag must be unique to one deployment and round. A round that is posted again reuses the same file."""
    y = (np.asarray(q, np.int64) * n_i).astype(np.uint64)
    for j, pub in enumerate(publics):
        if j != i:
            m = pair_mask(key, pub, tag + bytes([min(i, j), max(i, j)]), len(y))
            y = y + m if i < j else y - m         # uint64 arithmetic wraps modulo 2**64
    return y


def aggregate_masked(Y, n):
    return tdiv(np.sum(np.asarray(Y, np.uint64), 0, dtype=np.uint64).astype(np.int64), int(sum(n)))
