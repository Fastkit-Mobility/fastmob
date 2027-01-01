"""Density integration and numerical optimization for distance models."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

_NODES, _WEIGHTS = np.polynomial.legendre.leggauss(8)
_BOUND_MARGIN = 1e-3


@dataclass(frozen=True)
class _Param:
    name: str
    low: float
    high: float
    log: bool = False


def _default_specs(family: str, xmin: float, xmax: float, max_cutoff: float) -> list[_Param]:
    if family == "powerlaw":
        return [_Param("beta", 0.01, 10.0)]
    if family == "exponential":
        return [_Param("kappa", xmin * 0.01, max_cutoff, log=True)]
    if family == "lognormal":
        return [_Param("mu", math.log(xmin) - 5.0, math.log(xmax) + 5.0), _Param("sigma", 0.02, 10.0, log=True)]
    if family == "shifted_powerlaw":
        return [_Param("r0", xmin * 0.01, xmax, log=True), _Param("beta", 0.01, 6.0)]
    if family == "truncated_powerlaw":
        return [
            _Param("r0", xmin * 0.01, xmax, log=True),
            _Param("beta", 0.01, 6.0),
            _Param("kappa", xmin, max_cutoff, log=True),
        ]
    raise ValueError(f"Unknown family {family!r}; choose from {sorted(FAMILIES)}")


def _specs(
    family: str,
    xmin: float,
    xmax: float,
    max_cutoff: float,
    bounds: dict[str, tuple[float, float]] | None = None,
) -> list[_Param]:
    specs = _default_specs(family, xmin, xmax, max_cutoff)
    if not bounds:
        return specs
    names = [sp.name for sp in specs]
    unknown = sorted(set(bounds) - set(names))
    if unknown:
        raise ValueError(f"bounds names {unknown} are not parameters of {family!r}; its parameters are {names}")
    out = []
    for sp in specs:
        if sp.name in bounds:
            low, high = (float(b) for b in bounds[sp.name])
            if not low < high or (sp.log and low <= 0):
                raise ValueError(f"bounds for {sp.name!r} must satisfy low < high" + (" and low > 0" if sp.log else ""))
            sp = _Param(sp.name, low, high, sp.log)
        out.append(sp)
    return out


def _log_density(family: str, x: np.ndarray, p: Sequence[float]) -> np.ndarray:
    if family == "powerlaw":
        return -p[0] * np.log(x)
    if family == "exponential":
        return -x / p[0]
    if family == "lognormal":
        z = np.log(x)
        return -z - (z - p[0]) ** 2 / (2.0 * p[1] ** 2)
    if family == "shifted_powerlaw":
        return -p[1] * np.log(x + p[0])
    return -p[1] * np.log(x + p[0]) - x / p[2]  # truncated_powerlaw: r0, beta, kappa


FAMILIES = ("powerlaw", "shifted_powerlaw", "exponential", "lognormal", "truncated_powerlaw")


def _to_params(u: np.ndarray, specs: list[_Param]) -> np.ndarray:
    s = 1.0 / (1.0 + np.exp(-np.clip(u, -30.0, 30.0)))
    out = np.empty(len(specs))
    for i, sp in enumerate(specs):
        if sp.log:
            out[i] = math.exp(math.log(sp.low) + (math.log(sp.high) - math.log(sp.low)) * s[i])
        else:
            out[i] = sp.low + (sp.high - sp.low) * s[i]
    return out


def _to_unconstrained(p: Sequence[float], specs: list[_Param]) -> np.ndarray:
    u = np.empty(len(specs))
    for i, sp in enumerate(specs):
        if sp.log:
            s = (math.log(p[i]) - math.log(sp.low)) / (math.log(sp.high) - math.log(sp.low))
        else:
            s = (p[i] - sp.low) / (sp.high - sp.low)
        s = min(max(s, 1e-9), 1 - 1e-9)
        u[i] = math.log(s / (1.0 - s))
    return u


# A parameter on this edge is a legitimate limit of the family, a simpler model, not a distorted shape.
_LIMITS = {
    ("shifted_powerlaw", "r0", -1): "powerlaw",
    ("truncated_powerlaw", "r0", -1): "power law with exponential cutoff (r0 = 0)",
    ("truncated_powerlaw", "kappa", 1): "shifted_powerlaw",
}


def _position(p: float, sp: _Param) -> float:
    if sp.log:
        return (math.log(p) - math.log(sp.low)) / (math.log(sp.high) - math.log(sp.low))
    return (p - sp.low) / (sp.high - sp.low)


class _Grid:
    """Geometric bins and the quadrature nodes inside them."""

    def __init__(self, xmin: float, xmax: float, bins: int) -> None:
        self.edges = np.geomspace(xmin, xmax, bins + 1)
        half = (self.edges[1:] - self.edges[:-1]) / 2.0
        mid = (self.edges[1:] + self.edges[:-1]) / 2.0
        self.x = mid[:, None] + half[:, None] * _NODES[None, :]
        self.w = half[:, None] * _WEIGHTS[None, :]

    def masses(self, family: str, p: Sequence[float]) -> np.ndarray:
        logf = _log_density(family, self.x, p)
        logf -= logf.max()
        mass = (self.w * np.exp(logf)).sum(axis=1)
        return mass / mass.sum()


def _neg_ll(family: str, grid: _Grid, counts: np.ndarray, values: np.ndarray | None, p: Sequence[float]) -> float:
    """Negative log-likelihood: grouped (from the bin counts) or, when ``values`` is given, exact."""
    with np.errstate(all="ignore"):
        if values is None:
            mass = grid.masses(family, p)
            if not np.all(np.isfinite(mass)):
                return 1e300
            return float(-(counts * np.log(np.clip(mass, 1e-300, None))).sum())
        logf = _log_density(family, grid.x, p)
        shift = logf.max()
        total = (grid.w * np.exp(logf - shift)).sum()
        ll = _log_density(family, values, p).sum() - len(values) * (shift + np.log(total))
    return float(-ll) if np.isfinite(ll) else 1e300


def _neg_loglik(
    u: np.ndarray,
    family: str,
    specs: list[_Param],
    grid: _Grid,
    counts: np.ndarray,
    values: np.ndarray | None = None,
) -> float:
    return _neg_ll(family, grid, counts, values, _to_params(u, specs))


def _nelder_mead(
    f,
    x0: np.ndarray,
    step: float = 0.5,
    max_iter: int = 400,
    tol: float = 1e-9,
) -> tuple[np.ndarray, float]:
    n = len(x0)
    simplex = np.vstack([x0] + [x0 + step * np.eye(n)[i] for i in range(n)])
    values = np.array([f(v) for v in simplex])
    for _ in range(max_iter):
        order = np.argsort(values)
        simplex, values = simplex[order], values[order]
        if abs(values[-1] - values[0]) < tol * (1.0 + abs(values[0])) and np.ptp(simplex, axis=0).max() < 1e-6:
            break
        centroid = simplex[:-1].mean(axis=0)
        reflected = centroid + (centroid - simplex[-1])
        fr = f(reflected)
        if fr < values[0]:
            expanded = centroid + 2.0 * (centroid - simplex[-1])
            fe = f(expanded)
            simplex[-1], values[-1] = (expanded, fe) if fe < fr else (reflected, fr)
        elif fr < values[-2]:
            simplex[-1], values[-1] = reflected, fr
        else:
            contracted = centroid + 0.5 * ((reflected if fr < values[-1] else simplex[-1]) - centroid)
            fc = f(contracted)
            if fc < min(fr, values[-1]):
                simplex[-1], values[-1] = contracted, fc
            else:
                simplex[1:] = simplex[0] + 0.5 * (simplex[1:] - simplex[0])
                values[1:] = [f(v) for v in simplex[1:]]
    best = int(np.argmin(values))
    return simplex[best], float(values[best])


def _fit_counts(
    family: str,
    specs: list[_Param],
    grid: _Grid,
    counts: np.ndarray,
    starts: list[np.ndarray],
    *,
    step: float = 0.5,
    max_iter: int = 400,
    values: np.ndarray | None = None,
) -> tuple[np.ndarray, float]:
    def objective(u):
        return _neg_loglik(u, family, specs, grid, counts, values)

    best_u, best_f = None, math.inf
    for start in starts:
        u, value = _nelder_mead(objective, start, step=step, max_iter=max_iter)
        if value < best_f:
            best_u, best_f = u, value
    u, value = _nelder_mead(objective, best_u, step=0.05, max_iter=max_iter)  # polish
    return (u, value) if value < best_f else (best_u, best_f)


def _ks(counts: np.ndarray, mass: np.ndarray) -> float:
    return float(np.abs(np.cumsum(counts) / counts.sum() - np.cumsum(mass)).max())
