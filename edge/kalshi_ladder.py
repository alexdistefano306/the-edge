"""Kalshi 'X+' threshold ladders -> P(over line). A ladder is rungs
[(k, P(X>=k)), ...]; the survival P(X>=k) is monotone non-increasing in k.
Over a DFS line L means X > L, i.e. X >= m where m = floor(L)+1 (== ceil(L)
for the usual half-integer lines, and correct for integer lines too).

Stdlib only (no scipy). Interpolation is log-linear on the survival values
between the two bracketing rungs — monotone-preserving and trivial. Refuse
extrapolation more than one ladder step beyond the outer rungs (return None)."""
import math


def p_over(rungs, line):
    pts = sorted((int(k), float(p)) for k, p in rungs if p is not None)
    if not pts:
        return None
    m = math.floor(line) + 1
    ks = [k for k, _ in pts]
    surv = dict(pts)
    if m in surv:
        return surv[m]
    lo = max((k for k in ks if k < m), default=None)
    hi = min((k for k in ks if k > m), default=None)
    if lo is None or hi is None:
        return None  # outside the rung range -> no extrapolation
    step = min(b - a for a, b in zip(ks, ks[1:]))  # nominal ladder step
    if (m - lo) > step and (hi - m) > step:
        return None  # gap too wide to trust
    p_lo, p_hi = surv[lo], surv[hi]
    # log-linear on survival (guard zeros); clamp to [p_hi, p_lo] (monotone)
    if p_lo <= 0 or p_hi <= 0:
        frac = (m - lo) / (hi - lo)
        return p_lo + frac * (p_hi - p_lo)
    frac = (m - lo) / (hi - lo)
    val = math.exp(math.log(p_lo) + frac * (math.log(p_hi) - math.log(p_lo)))
    return max(min(val, p_lo), p_hi)
