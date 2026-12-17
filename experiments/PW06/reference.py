"""Numerical signal-flow reference. Does not call any conversion or correction."""
from dataclasses import replace
from random import Random

from model import Boxes, Ten

DUT = (.2+.1j, .65-.2j, .12-.04j, -.15+.08j)
BASE = Boxes()
ASYM = Boxes(.02+.01j, .10-.03j, 1.1+.2j, .81-.09j,
             -.01+.02j, -.08+.02j, .95-.12j, .82+.08j)
JOINT = replace(ASYM, gf=.12-.04j, gr=-.09+.06j)
CASES = (
    ("UNITY", BASE),
    ("GF", replace(BASE, gf=.18)),
    ("GR", replace(BASE, gr=-.15j)),
    ("K", replace(BASE, e10=.8+.6j, e01=.8-.6j)),
    ("NO_SWITCH", ASYM),
    ("DF_GR", replace(BASE, e00=.08j, gr=.15-.1j)),
    ("DR_GF", replace(BASE, e33=-.09, gf=.2+.12j)),
    ("F_ONLY", replace(JOINT, gr=0)),
    ("R_ONLY", replace(JOINT, gf=0)),
    ("JOINT", JOINT),
    ("PHASE", replace(JOINT, e10=.4+.8j, e23=.7-.6j, gf=.23j, gr=-.17j)),
)
FREQ = tuple(1_000_000_000+i*100_000_000 for i in range(len(CASES)))


def solve(rows):
    # Small dense complex system with partial pivoting. Last column is RHS.
    n = len(rows)
    for i in range(n):
        pivot = max(range(i, n), key=lambda j: abs(rows[j][i]))
        rows[i], rows[pivot] = rows[pivot], rows[i]
        scale = rows[i][i]
        if abs(scale) < 1e-12:
            raise ValueError("singular reference circuit")
        rows[i] = [v/scale for v in rows[i]]
        for j in range(n):
            if j != i:
                factor = rows[j][i]
                rows[j] = [v-factor*u for v, u in zip(rows[j], rows[i])]
    return [r[-1] for r in rows]


def network(e, s=DUT):
    """Solve all eight wave nodes for each termination. No normalized k here."""
    s11, s21, s12, s22 = s

    def state(forward):
        # Unknowns: a0 b0 a1 b1 a2 b2 a3 b3 | RHS
        rows = [
            [-e.e00, 1, 0, -e.e01, 0, 0, 0, 0, 0],
            [-e.e10, 0, 1, -e.e11, 0, 0, 0, 0, 0],
            [0, 0, -s11, 1, -s12, 0, 0, 0, 0],
            [0, 0, -s21, 0, -s22, 1, 0, 0, 0],
            [0, 0, 0, 0, 1, -e.e22, -e.e23, 0, 0],
            [0, 0, 0, 0, 0, -e.e32, -e.e33, 1, 0],
            [1, 0 if forward else -e.gr, 0, 0, 0, 0, 0, 0, int(forward)],
            [0, 0, 0, 0, 0, 0, 1, -e.gf if forward else 0, int(not forward)],
        ]
        a0, b0, _, _, _, _, a3, b3 = solve(rows)
        return a0, b0, a3, b3

    return state(True) + state(False)


def solt(e):
    # Matched opposite port, ideal O/S/L at both ends, followed by a flush thru.
    op, sh, ld = (network(e, (r, 0, 0, r)) for r in (1, -1, 0))
    th = network(e, (0, 1, 1, 0))

    def fit(i, j):
        d = ld[i]
        p, n = op[i]-d, sh[i]-d
        source = (p+n)/(p-n)
        reflection = p*(1-source)
        u = (th[i]-d)/reflection
        load = u/(1+source*u)
        transmission = th[j]*(1-source*load)
        return d, source, reflection, load, transmission
    return Ten(*fit(1, 3), *fit(7, 5))


def random_cases(count, seed):
    rng = Random(seed)

    def draw(r):
        return complex(rng.uniform(-r, r), rng.uniform(-r, r))

    for i in range(count):
        e = Boxes(draw(.08), draw(.2), 1+draw(.4), 1+draw(.4),
                  draw(.08), draw(.2), 1+draw(.4), 1+draw(.4),
                  0 if i % 4 == 0 else draw(.22), 0 if i % 5 == 0 else draw(.22))
        yield e, (draw(.25), draw(.5), draw(.32), draw(.23))


def vector_file():
    header = "! PW06 synthetic raw ratios. S11 S21 S12 S22\n# Hz S RI R 50\n"
    lines = []
    for hz, (_, e) in zip(FREQ, CASES, strict=True):
        _, m11, _, m21, _, m12, _, m22 = network(e)
        lines.append(str(hz)+" "+" ".join(f"{x.real:.16g} {x.imag:.16g}"
                                           for x in (m11, m21, m12, m22)))
    return header+"\n".join(lines)+"\n"
