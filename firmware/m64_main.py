# HoloStare-M64 beam controller - MicroPython for Raspberry Pi Pico / Pico 2.
#
# Drives the 64 channel registers of the eight daisy-chained tiles (74HCT595 per channel:
# QA..QF = phase bits 1..6 of the HMC648A, QG = channel mute, QH unused) and the global
# T/R lines.  In a deployed system TXEN comes from the radio's TDD gate; the Pico drives it
# here for bench tests.
#
# Wiring to J2 of tile 0 (tile t J2-9 SER_OUT -> tile t+1 J2-3 SER_IN; SRCLK/RCLK/TXEN/TXEN_N
# bussed to all tiles; 33 R series resistor at the Pico on SRCLK and RCLK):
#   J2-1 +5V (sense only, power comes on J3)   J2-2,4,10 GND <- Pico GND
#   J2-3 SER    <- GP2       J2-5 SRCLK <- GP3      J2-6 RCLK <- GP4
#   J2-7 TXEN   <- GP6       J2-8 TXEN_N <- GP7
#   GP8 SYNC -> receiver trigger: a 1 us pulse at every frame latch during a sounding
#
# The 512-bit frame is shifted by a PIO state machine at SRCLK = 10 MHz (51 us).  The 595's
# output latch holds the current frame while the next one shifts in, so frames change every
# FRAME_US with no gap.
#
# USB serial protocol (one line per command):
#   P <128 hex>      64 phase codes, 2 hex digits per element e = row*8 + col (0..63 = n x 5.625 deg,
#                    +0x40 = mute that channel); calibration and tile rotation are added here
#   S <128 hex>      STARING SOUNDING: plays 73 frames (64 Hadamard 0/180 deg patterns plus the
#                    given reference codes every 8th frame) in RX, one frame every FRAME_US, with a
#                    SYNC pulse per frame.  The host measures the user's pilot in each frame and
#                    computes the per-element channel (control/stare.py)
#   B <theta> <phi>  steer a far-field beam (degrees)
#   F <x> <y> <z>    focus on a point (metres, panel frame) - near-field spot
#   K R|T <128 hex>  store the RX or TX calibration table (codes added to every frame in that mode)
#   X 1 | X 0        transmit / receive (switches + LNA enable)
#   M                mute all channels          ?   prints "HOLOSTARE-M64 OK"
# Replies "OK <us>" with the load time in microseconds.
import math
import sys
import time

N, DX, DY, F0 = 8, 0.042, 0.046, 3.55e9
K0 = 2 * math.pi * F0 / 299792458.0
PH_INVERT = False          # set True if bench test shows HMC648A bit logic is inverted
MUTE = 0x40
FRAME_US = 71              # sounding frame = 2 OFDM symbols at 30 kHz SCS; must exceed the 51 us shift
REF_EVERY = 8


# ---------------------------------------------------------------- pure functions (host-tested)
def chain_index(e):
    """element e (row*8+col, row 0 = top, col 0 = left, seen from the radiating side)
    -> (position in the register chain, rotation flip).
    Tiles are 4 columns x 2 rows, arranged 2 across x 4 down, parts facing the back, so seen
    from the front a tile's channel columns run right-to-left (board x is mirrored).  Inside a
    tile the bottom-row channels are the top-row layout turned 180 deg, so their dipoles are
    fed in anti-phase.  Tile t is the t-th tile on the SER chain (cable order: top-right,
    top-left, then the next tile row)."""
    row, col = divmod(e, N)
    tile = (row // 2) * 2 + (1 - col // 4)
    ch = (row % 2) * 4 + (3 - col % 4)
    return tile * 8 + ch, (row % 2) == 1


def registers(codes, cal):
    """64 element codes -> 64 register bytes in chain order (calibration and flips applied)."""
    reg = bytearray(64)
    for e in range(64):
        pos, flip = chain_index(e)
        c = codes[e]
        ph = (c + cal[e] + (32 if flip else 0)) & 0x3F
        if PH_INVERT:
            ph ^= 0x3F
        reg[pos] = ph | (MUTE if c & MUTE else 0)          # QA..QF phase, QG mute
    return reg


def pack(reg):
    """register bytes -> 16 32-bit words, in shift order: last register first, QH first.
    The PIO shifts each word MSB first."""
    stream = bytes(reg[pos] for pos in range(63, -1, -1))
    return [int.from_bytes(stream[i:i + 4], 'big') for i in range(0, 64, 4)]


def hadamard_row(k):
    """codes for row k of the 64x64 Sylvester Hadamard matrix: 0 deg where +1, 180 deg where -1."""
    out = []
    for n in range(64):
        b, x = 0, k & n
        while x:
            b ^= x & 1
            x >>= 1
        out.append(32 if b else 0)
    return out


def sounding_plan(ref):
    """73 frames: the reference codes before every 8th Hadamard row and once at the end
    (same order as control/stare.py sounding_plan)."""
    plan = []
    for k in range(64):
        if k % REF_EVERY == 0:
            plan.append(list(ref))
        plan.append(hadamard_row(k))
    plan.append(list(ref))
    return plan


def xy(e):
    row, col = divmod(e, N)
    return (col - (N - 1) / 2) * DX, ((N - 1) / 2 - row) * DY


def code(phase):
    return int(round((phase % (2 * math.pi)) / (2 * math.pi) * 64)) & 0x3F


def beam(theta, phi):
    th, ph = math.radians(theta), math.radians(phi)
    u, v = math.sin(th) * math.cos(ph), math.sin(th) * math.sin(ph)
    return [code(-K0 * (x * u + y * v)) for x, y in map(xy, range(64))]


def focus(px, py, pz):
    return [code(K0 * math.sqrt((px - x) ** 2 + (py - y) ** 2 + pz ** 2)) for x, y in map(xy, range(64))]


# ------------------------------------------------------------------------------- hardware
def run():
    import array
    import rp2
    from machine import Pin

    @rp2.asm_pio(out_init=rp2.PIO.OUT_LOW, sideset_init=rp2.PIO.OUT_LOW,
                 out_shiftdir=rp2.PIO.SHIFT_LEFT, autopull=True, pull_thresh=32,
                 fifo_join=rp2.PIO.JOIN_TX)
    def shifter():
        out(pins, 1).side(0)      # noqa: F821  data out, SRCLK low
        nop().side(1)             # noqa: F821  SRCLK rising edge shifts the chain

    sm = rp2.StateMachine(0, shifter, freq=20_000_000, out_base=Pin(2), sideset_base=Pin(3))
    sm.active(1)
    RCLK, SYNC = Pin(4, Pin.OUT, value=0), Pin(8, Pin.OUT, value=0)
    TXEN, TXEN_N = Pin(6, Pin.OUT, value=0), Pin(7, Pin.OUT, value=1)

    def readcal(name):
        try:
            c = bytearray(open(name, 'rb').read())
            assert len(c) == 64
            return c
        except Exception:
            return bytearray(64)

    cal = {0: readcal('cal_rx.bin'), 1: readcal('cal_tx.bin')}
    state = {'tx': 0}

    def shift(words):
        sm.put(words)
        while sm.tx_fifo():
            pass
        time.sleep_us(4)                                   # last word leaves the OSR (3.2 us)

    def latch():
        RCLK.value(1)
        RCLK.value(0)

    def load(codes):
        t = time.ticks_us()
        shift(array.array('I', pack(registers(codes, cal[state['tx']]))))
        latch()
        return time.ticks_diff(time.ticks_us(), t)

    def sounding(ref):
        if state['tx']:
            return 'ERR sounding needs RX (X 0)'
        frames = [array.array('I', pack(registers(c, cal[0]))) for c in sounding_plan(ref)]
        shift(frames[0])
        t0 = time.ticks_us()
        late = 0
        for i in range(len(frames)):
            latch()
            SYNC.value(1)
            if i + 1 < len(frames):
                shift(frames[i + 1])
            SYNC.value(0)
            due = time.ticks_add(t0, (i + 1) * FRAME_US)
            if time.ticks_diff(due, time.ticks_us()) < 0:
                late += 1
            while time.ticks_diff(due, time.ticks_us()) > 0:
                pass
        return 'OK %d frames %d us late %d' % (len(frames), FRAME_US, late)

    def tx(on):
        TXEN_N.value(0 if on else 1)       # break-before-make between the two lines
        TXEN.value(1 if on else 0)
        state['tx'] = 1 if on else 0

    load([MUTE] * 64)
    while True:
        line = sys.stdin.readline().strip()
        if not line:
            continue
        cmd, arg = line[0].upper(), line[1:].strip()
        try:
            if cmd == 'P':
                print('OK', load(list(bytes.fromhex(arg))))
            elif cmd == 'S':
                print(sounding(list(bytes.fromhex(arg))))
            elif cmd == 'B':
                print('OK', load(beam(*map(float, arg.split()))))
            elif cmd == 'F':
                print('OK', load(focus(*map(float, arg.split()))))
            elif cmd == 'K':
                which, hexs = arg.split()
                m = 1 if which.upper() == 'T' else 0
                cal[m] = bytearray(bytes.fromhex(hexs))
                open('cal_tx.bin' if m else 'cal_rx.bin', 'wb').write(cal[m])
                print('OK cal', 'tx' if m else 'rx')
            elif cmd == 'X':
                tx(arg == '1')
                print('OK tx' if arg == '1' else 'OK rx')
            elif cmd == 'M':
                print('OK', load([MUTE] * 64))
            elif cmd == '?':
                print('HOLOSTARE-M64 OK')
            else:
                print('ERR unknown')
        except Exception as ex:
            print('ERR', ex)


if __name__ == '__main__':
    run()
