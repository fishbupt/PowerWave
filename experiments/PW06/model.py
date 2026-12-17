"""PW06. Complex coefficients at one frequency. S order is 11,21,12,22."""
from dataclasses import dataclass
from math import isfinite

EPS = 1e-12
SKEYS = ("S11", "S21", "S12", "S22")
WKEYS = ("a1F", "b1F", "a2F", "b2F", "a1R", "b1R", "a2R", "b2R")


def checked(*args):
    if not all(isfinite(abs(x)) for x in args):
        raise ValueError("nonfinite coefficient or wave")


def divide(a, b, label):
    checked(a, b)
    if abs(b) < EPS:
        raise ValueError("singular " + label)
    return a / b


@dataclass(frozen=True)
class Boxes:
    e00: complex = 0
    e11: complex = 0
    e10: complex = 1
    e01: complex = 1
    e33: complex = 0
    e22: complex = 0
    e23: complex = 1
    e32: complex = 1
    gf: complex = 0
    gr: complex = 0

    def normalized(self):
        # Seven observable box combinations plus the two switch terms.
        return (self.e00, self.e11, self.e10*self.e01, self.e33, self.e22,
                self.e23*self.e32, divide(self.e10, self.e23, "e23"), self.gf, self.gr)


@dataclass(frozen=True)
class Ten:
    df: complex
    sf: complex
    rf: complex
    lf: complex
    tf: complex
    dr: complex
    sr: complex
    rr: complex
    lr: complex
    tr: complex


def to10(box):
    df, sf, rf, dr, sr, rr, k, gf, gr = box.normalized()
    checked(df, sf, rf, dr, sr, rr, k, gf, gr)
    if min(abs(k), abs(rf), abs(rr)) < EPS:
        raise ValueError("singular tracking")
    cf = divide(rr, 1-dr*gf, "forward switch")
    cr = divide(rf, 1-df*gr, "reverse switch")
    return Ten(df, sf, rf, sr+gf*cf, k*cf, dr, sr, rr, sf+gr*cr, cr/k)


def inverse_terms(t):
    checked(*vars(t).values())
    cf = t.rr + t.dr*(t.lf-t.sr)
    cr = t.rf + t.df*(t.lr-t.sf)
    gf = divide(t.lf-t.sr, cf, "CF")
    gr = divide(t.lr-t.sf, cr, "CR")
    kf = divide(t.tf, cf, "CF")
    kr = divide(cr, t.tr, "ETR")
    mismatch = abs(kf-kr)/max(abs(kf), abs(kr), EPS)
    return gf, gr, kf, kr, mismatch


def to8(t, g=1, tol=1e-10):
    gf, gr, kf, kr, mismatch = inverse_terms(t)
    if mismatch > tol:
        raise ValueError(f"inconsistent k: {mismatch:.6g}")
    if min(abs(t.rf), abs(t.rr), abs(kf)) < EPS:
        raise ValueError("singular tracking")
    return Boxes(t.df, t.sf, kf*g, divide(t.rf, kf*g, "kg"),
                 t.dr, t.sr, g, divide(t.rr, g, "g"), gf, gr)


def correct10(t, measured):
    m11, m21, m12, m22 = measured
    u, v = divide(m11-t.df, t.rf, "RF"), divide(m21, t.tf, "TF")
    w, z = divide(m12, t.tr, "TR"), divide(m22-t.dr, t.rr, "RR")
    det = (1+t.sf*u)*(1+t.sr*z) - t.lf*t.lr*v*w
    return tuple(divide(x, det, "10-term determinant") for x in (
        u*(1+t.sr*z)-t.lf*v*w, v*(1+(t.sr-t.lf)*z),
        w*(1+(t.sf-t.lr)*u), z*(1+t.sf*u)-t.lr*v*w))


def dut_columns(e, waves):
    # No switch term is used to replace an observed reference wave.
    def column(a0, b0, a3, b3):
        b1 = divide(b0-e.e00*a0, e.e01, "e01")
        b2 = divide(b3-e.e33*a3, e.e32, "e32")
        return e.e10*a0+e.e11*b1, b1, e.e23*a3+e.e22*b2, b2
    return column(*waves[:4]), column(*waves[4:])


def correct8(e, waves):
    (a, b, c, d), (x, y, z, w) = dut_columns(e, waves)
    det = a*z-c*x
    if abs(det) <= 1e-8*max(abs(a), abs(c))*max(abs(x), abs(z)):
        raise ValueError("dependent DUT excitations")
    return tuple(divide(v, det, "8-term determinant") for v in
                 (b*z-y*c, d*z-w*c, a*y-x*b, a*w-x*d))


def measured(waves):
    a, b, _, d, _, y, z, w = waves
    return (divide(b, a, "a0F"), divide(d, a, "a0F"),
            divide(y, z, "a3R"), divide(w, z, "a3R"))


def error(xs, ys):
    values = [abs(a-b) for a, b in zip(xs, ys, strict=True)]
    checked(*values)
    return max(values)
