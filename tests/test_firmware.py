"""Host test of the Pico firmware's pure functions: frame packing against a bit-level model of
the 64-register 74HCT595 chain, and the sounding plan against control/stare.py.
    python tests/test_firmware.py"""
import importlib.util
import os
import sys

import numpy as np

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
sys.path.insert(0, os.path.join(ROOT, 'control'))
import stare  # noqa: E402

spec = importlib.util.spec_from_file_location('fw', os.path.join(ROOT, 'firmware', 'm64_main.py'))
fw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fw)                      # run() is not called: no machine/rp2 needed


def shift_chain(words):
    """Model: on each SRCLK edge SER -> QA, QA -> QB ... QH -> next register's SER."""
    q = [[0] * 8 for _ in range(64)]             # q[pos][0] = QA ... q[pos][7] = QH
    for w in words:
        for i in range(31, -1, -1):              # PIO shifts each word MSB first
            carry = (w >> i) & 1
            for pos in range(64):
                out = q[pos][7]
                q[pos] = [carry] + q[pos][:7]
                carry = out
    return [sum(b << k for k, b in enumerate(r)) for r in q]


rng = np.random.default_rng(0)
cal = bytearray(rng.integers(0, 64, 64).tolist())
for trial in range(20):
    codes = rng.integers(0, 64, 64).tolist()
    codes[rng.integers(64)] |= fw.MUTE
    latched = shift_chain(fw.pack(fw.registers(codes, cal)))
    for e in range(64):
        pos, flip = fw.chain_index(e)
        want = ((codes[e] + cal[e] + (32 if flip else 0)) & 0x3F) | (codes[e] & fw.MUTE)
        assert latched[pos] == want, (trial, e, latched[pos], want)
assert sorted(fw.chain_index(e)[0] for e in range(64)) == list(range(64))
print('packing: 20 random frames land in the right registers (incl. cal, flip, mute)')

ref = rng.integers(0, 64, 64)
codes, is_ref, row = stare.sounding_plan(ref)
fwplan = fw.sounding_plan(ref.tolist())
assert np.array_equal(np.array(fwplan), codes), 'plan mismatch'
H = stare.HAD
assert np.array_equal(H.T @ H, 64 * np.eye(64, dtype=int))
print(f'sounding plan: firmware and host agree on all {len(fwplan)} frames; Hadamard is orthogonal')
