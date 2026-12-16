"""Offline input and hypothesis checks only. No VISA, no measured data."""
from pathlib import Path
import math
import re
import numpy as np


def check_settings():
    doc = (Path(__file__).resolve().parents[2] / "true_mode_readme.md").read_text("utf-8")
    commands = re.findall(r'^SENS1:CORR:CSET:ETERM "([^"]+)",(.*)$', doc, re.M)
    expected = {"ResponseTracking(b2)": [1, 1, 1, 2, 1]}
    for port, values in [(2, [0, 0, .25, 0, 0]), (1, [0, 0, 0, 0, .2])]:
        for source in range(1, 5):
            term = "SourceMatch" if port == source else "LoadMatch"
            expected[f"{term}({port},{source})"] = values
    assert len(commands) == len(expected) and set(dict(commands)) == set(expected)
    for key, pairs in commands:
        ri = np.array([float(x) for x in pairs.split(",")]).reshape(5, 2)
        np.testing.assert_array_equal(ri[:, 0] + 1j * ri[:, 1], expected[key])


def q(w):
    return f"{w[3] / w[1]:8.5f}" if abs(w[1]) > 1e-10 else "      NA"


def check():
    check_settings()
    lines = Path(__file__).with_name("true_mode_raw.s4p").read_text("ascii").splitlines()
    data = [s.split("!")[0].strip() for s in lines if s.split("!")[0].strip()]
    assert data.pop(0) == "# GHz S RI R 50"
    rows = np.array([float(x) for x in " ".join(data).split()]).reshape(5, 33)
    np.testing.assert_allclose(rows[:, 0], np.linspace(1, 2, 5))
    raw = (rows[:, 1::2] + 1j * rows[:, 2::2]).reshape(5, 4, 4)
    for k, m in enumerate(raw):
        s = np.array([[0, .45, 0, .09], [.45, .4, .18, 0],
                      [0, .18, 0, .45], [.09, 0, .45, 0]])
        if k == 0:
            s[0, 3] = s[3, 0] = s[1, 2] = s[2, 1] = s[1, 1] = 0
        if k == 4:
            s[0, 0] = .5
            s[1, 1] = 0
        gamma = np.diag([.2 if k == 4 else 0, .25 if k == 2 else 0, 0, 0])
        np.testing.assert_allclose(m, s @ (np.eye(4) + gamma @ m), atol=1e-12, rtol=0)
        assert max(np.linalg.norm(x, 2) for x in (m, s)) < 1
        print(f"F{k}     b2_ACT   b4_ACT  b2_MATC  b4_MATC   Q_RESP    Q_ACT   Q_MATC")
        for label, (u, v) in {"SE1": (1, 0), "SE3": (0, 1), "DM": (1, -1), "CM": (1, 1)}.items():
            a = np.array([float(u), 0., float(v), 0.])
            a[1] = gamma[1, 1] * (s[1] @ a) / (1 - gamma[1, 1] * s[1, 1])
            b = s @ a
            g = a - gamma @ b
            np.testing.assert_allclose(m @ g, b, atol=1e-12, rtol=0)
            bm = s @ [u, 0, v, 0]
            br = b.copy()
            if k == 3:
                br[1] /= 2
            print(f"{label:4} {b[1]:8.5f} {b[3]:8.5f} {bm[1]:8.5f} {bm[3]:8.5f} {q(br)} {q(b)} {q(bm)}")
            if k == 2:
                assert math.isclose(bm[1], .9*b[1])
            if k == 4 and label == "DM":
                assert math.isclose((s @ g)[3] / (s @ g)[1], -1.64)
    print("Offline input checks passed. No instrument data used.")


if __name__ == "__main__":
    check()
