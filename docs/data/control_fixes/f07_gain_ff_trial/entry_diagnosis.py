"""Compare d-current slopes at the onset of the nominal T3 generator transient.

Run directly after run_gain_ff. Slopes are centred secants over 100 µs.
The reference is the stationary voltage ellipse at the actual speed and q setpoint.
It uses the root closest to zero and omits the dynamic L di/dt terms.
"""

import json
from pathlib import Path

import numpy as np
from scipy.io import loadmat


RESULTS = Path(__file__).resolve().parents[4] / "tmp/f07_gain_ff_trial/results"
TIMES = (1.50330, 1.50476, 1.50522)


def stationary_d(w, q, voltage, cfg):
    omega = cfg["PolePairs"] * w
    rs, ld, lq, psi = (cfg[k] for k in ("Rs", "Ld", "Lq", "Psi"))
    ud0 = -omega * lq * q
    uq0 = rs * q + omega * psi
    a = rs**2 + (omega * ld)**2
    b = 2 * (rs * ud0 + omega * ld * uq0)
    c = ud0**2 + uq0**2 - voltage**2
    return (-b + np.sqrt(b**2 - 4*a*c)) / (2*a)


def analyse(path):
    names = ["t", "w", "iqref", "idref", "id", "iq", "ufw", "ud", "uq",
             "ffApplied", "ffRaw", "configJSON"]
    data = loadmat(path, squeeze_me=True, variable_names=names)
    cfg = json.loads(data["configJSON"])
    t = data["t"]
    print(path.stem)
    print(" t[s]       w      Id(st)    Id*      Id     Iq-Iq*      Ud      Uq"
          "    |U|  |Ust(Id*,Iq*)|    dId(st)/dt    dId*/dt    dId/dt"
          "     dFF/dt   d(FFraw)/dt")
    for time in TIMES:
        indexes = np.searchsorted(t, (time-50e-6-1e-10, time-1e-10, time+50e-6-1e-10))
        left, center, right = indexes
        delta = t[right]-t[left]
        def slope(v):
            return (float(v[-1])-float(v[0])) / delta

        # Use only the three points in the local window. Some other points on
        # this profile lie outside the stationary ellipse at the selected q.
        w, q, u = (np.asarray(data[k][indexes], dtype=float) for k in ("w", "iqref", "ufw"))
        expected = stationary_d(w, q, u, cfg)
        assert np.isfinite(expected).all() and np.all(expected < 0)
        dref, d, ff, ff_raw = (data[k][indexes] for k in ("idref", "id", "ffApplied", "ffRaw"))
        omega = w[1]*cfg["PolePairs"]
        u_at_setpoint = np.hypot(cfg["Rs"]*dref[1] - omega*cfg["Lq"]*q[1],
                                 cfg["Rs"]*q[1] + omega*(cfg["Ld"]*dref[1] + cfg["Psi"]))
        ud, uq = data["ud"][center], data["uq"][center]
        print(f"{t[center]:8.5f} {w[1]:7.2f} {expected[1]:8.1f} {dref[1]:8.1f}"
              f" {d[1]:8.1f} {data['iq'][center]-q[1]:9.1f} {ud:7.2f} {uq:7.2f}"
              f" {np.hypot(ud,uq):7.2f} {u_at_setpoint:14.2f}"
              f" {slope(expected):12.0f} {slope(dref):10.0f}"
              f" {slope(d):10.0f} {slope(ff)/cfg['Ld']:10.0f} {slope(ff_raw)/cfg['Ld']:13.0f}")


if __name__ == "__main__":
    paths = sorted(RESULTS.glob("T3_acc_neg_F07_cc_440_nom__k*_f*.mat"))
    if not paths:
        raise SystemExit("Нет MAT для номинального T3_acc_neg C/C.")
    for case in paths:
        analyse(case)
