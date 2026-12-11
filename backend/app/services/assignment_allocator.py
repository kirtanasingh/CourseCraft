"""
Deterministic seeded personalisation tuple allocator (CourseCraft Assignment Generator).

Pure domain service with zero LLM or database dependencies:
- Enforces combinatorial capacity >= requested student count N
- Guarantees balanced per-dimension frequency counts in [floor(N/k), ceil(N/k)]
- Guarantees zero duplicate composite tuples across all N students
- Maximizes adjacent-student Hamming distance while preserving exact column balance
- Supports deterministic single-student regeneration with equivalent difficulty tier
"""

from __future__ import annotations

import hashlib
import itertools
import json
import math
import random
from collections import Counter
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


@dataclass(frozen=True)
class DimensionValue:
    value: str
    tier: float = 1.0


@dataclass(frozen=True)
class AssignmentDimension:
    name: str
    values: Tuple[DimensionValue, ...]


@dataclass(frozen=True)
class AllocatedSlot:
    index: int  # 0-based index
    values: Dict[str, str]
    tuple_key: Tuple[str, ...]
    tuple_hash: str
    difficulty_tier: float


@dataclass
class AllocationResult:
    slots: List[AllocatedSlot]
    seed: int
    capacity: int
    per_dimension_counts: Dict[str, Dict[str, int]]
    avg_neighbor_diff: float
    min_neighbor_diff: int
    base_seed: Optional[int] = None
    restarts_used: int = 1
    worst_tier_deviation: float = 0.0
    tier_tolerance: float = 1.2
    internal_target: float = 0.96
    tier_feasible: bool = True
    feasibility_reason: str = ""


class TierFeasibilityError(ValueError):
    """Raised when exact feasibility analysis proves difficulty-tier fairness is mathematically impossible."""

    def __init__(self, feasibility: Dict[str, Any]) -> None:
        self.error_code = "TIER_IMPOSSIBLE"
        self.feasibility = dict(feasibility)
        self.reason = str(feasibility.get("reason") or "Configuration difficulty tiers cannot satisfy tolerance.")
        self.tolerance = float(feasibility.get("tolerance") or 1.2)
        self.exact_min_dev = feasibility.get("exact_min_dev")
        super().__init__(self.reason)


def compute_tier_tolerance_for_dims(
    dimensions: Sequence[AssignmentDimension | Dict[str, Any]],
) -> float:
    """Match validator tolerance exactly: round(max(1.2, 0.4 * sum_of_spans), 3)."""
    dims = _normalize_dimensions(dimensions) if not all(isinstance(d, AssignmentDimension) for d in dimensions) else list(dimensions)
    total_span = 0.0
    for d in dims:
        tiers = [dv.tier for dv in d.values]
        if len(tiers) >= 2:
            total_span += max(tiers) - min(tiers)
    return round(max(1.2, 0.4 * total_span), 3)


def analyze_tier_feasibility(
    dimensions: Sequence[AssignmentDimension | Dict[str, Any]],
    total_students: int,
) -> Dict[str, Any]:
    """
    Analyze exact mathematical feasibility of `tier_fairness` under balanced [floor(N/k), ceil(N/k)]
    column counts.

    Proves impossibility deterministically in two exact structural cases + bounds check:
    1. When <= 1 dimension has tier span > 0: every other dimension contributes a constant tier sum
       C_rest to every student, so the multiset of student total tiers across ALL N students is
       completely invariant across permutations (varying only by which `r = N mod k` values get
       `ceil(N/k)` instead of `floor(N/k)` copies). Enumerating optimal vs extreme remainders yields
       the exact mathematically achievable minimum `worst_dev`.
    2. Across general multi-dimension inputs, check whether a dimension's mandatory `floor(N/k)` tail
       exceeds all cancellation capacity of remaining dimensions' spans combined with achievable means.
    """
    dims = _normalize_dimensions(dimensions)
    tolerance = compute_tier_tolerance_for_dims(dims)
    internal_target = round(0.8 * tolerance, 4)

    n = int(total_students)
    min_sum = 0.0
    max_sum = 0.0
    varying_dims: List[Tuple[int, AssignmentDimension]] = []
    const_offset = 0.0

    for j, d in enumerate(dims):
        tiers = sorted(dv.tier for dv in d.values)
        k = len(tiers)
        base, rem = divmod(n, k)
        base_sum = base * sum(tiers)
        min_sum += base_sum + sum(tiers[:rem])
        max_sum += base_sum + (sum(tiers[-rem:]) if rem > 0 else 0.0)
        if tiers[-1] - tiers[0] > 1e-9:
            varying_dims.append((j, d))
        else:
            const_offset += tiers[0]

    min_mean = round(min_sum / n, 3)
    max_mean = round(max_sum / n, 3)

    is_impossible = False
    reason = ""
    exact_min_dev: Optional[float] = None

    if len(varying_dims) == 0:
        exact_min_dev = 0.0
    elif len(varying_dims) == 1:
        _, vdim = varying_dims[0]
        vtiers = sorted(dv.tier for dv in vdim.values)
        k = len(vtiers)
        base, rem = divmod(n, k)
        # All values with count >= 1 appear; check if choosing low-sum or high-sum remainder can bring
        # both endpoints (vtiers[0]+const_offset and vtiers[-1]+const_offset) within tolerance.
        # Note: if base >= 1, EVERY tier value in vtiers is guaranteed to appear >= 1 time.
        # If base == 0 (rem = n < k), we could pick the `n` tightest tiers for counts!
        if base >= 1:
            t_low = const_offset + vtiers[0]
            t_high = const_offset + vtiers[-1]
            # Choosing extra `rem` copies changes mean in [min_mean, max_mean].
            # Minimum possible max(|t_low - m|, |t_high - m|) for m in [min_mean, max_mean]:
            mid = 0.5 * (t_low + t_high)
            clamped_m = round(min(max_mean, max(min_mean, mid)), 3)
            exact_min_dev = round(max(abs(t_low - clamped_m), abs(t_high - clamped_m)), 3)
            if exact_min_dev > tolerance:
                is_impossible = True
                reason = (
                    f"Single varying dimension '{vdim.name}' spans [{t_low:.1f}, {t_high:.1f}] "
                    f"with feasible mean range [{min_mean:.3f}, {max_mean:.3f}]; minimum possible "
                    f"deviation is {exact_min_dev:.3f} > tolerance {tolerance:.3f}."
                )
        else:
            # Find any `n`-subset window of sorted vtiers minimizing max deviation from subset mean
            best_win_dev = float("inf")
            for start in range(0, k - n + 1):
                sub = vtiers[start : start + n]
                m_sub = round(sum(sub) / n + const_offset, 3)
                d_sub = round(max(abs((x + const_offset) - m_sub) for x in sub), 3)
                best_win_dev = min(best_win_dev, d_sub)
            exact_min_dev = best_win_dev
            if exact_min_dev > tolerance:
                is_impossible = True
                reason = (
                    f"No {n}-value subset of single varying dimension '{vdim.name}' fits tolerance {tolerance:.3f} "
                    f"(best subset deviation={exact_min_dev:.3f})."
                )
    else:
        # Multi-dimension global bound: for each dimension j, the minimum tier value MUST appear
        # `floor(N/k_j)` times (when base >= 1). Even if EVERY such slot pairs with the MAXIMUM
        # possible tiers from all other dimensions, its row sum cannot exceed min_t_j + sum_{l!=j} max_t_l;
        # similarly max_t_j rows cannot go below max_t_j + sum_{l!=j} min_t_l.
        # Compute per-dimension worst forced gap cleanly.
        min_bounds = [min(dv.tier for dv in d.values) for d in dims]
        max_bounds = [max(dv.tier for dv in d.values) for d in dims]
        sum_mins = sum(min_bounds)
        sum_maxs = sum(max_bounds)
        best_possible_worst = 0.0
        for j, d in enumerate(dims):
            k = len(d.values)
            if n < k:
                continue
            # All rows containing min_bounds[j] have tier <= min_bounds[j] + (sum_maxs - max_bounds[j]).
            upper_for_min_j = min_bounds[j] + (sum_maxs - max_bounds[j])
            if upper_for_min_j < min_mean:
                best_possible_worst = max(best_possible_worst, round(min_mean - upper_for_min_j, 3))
            # All rows containing max_bounds[j] have tier >= max_bounds[j] + (sum_mins - min_bounds[j]).
            lower_for_max_j = max_bounds[j] + (sum_mins - min_bounds[j])
            if lower_for_max_j > max_mean:
                best_possible_worst = max(best_possible_worst, round(lower_for_max_j - max_mean, 3))
        if best_possible_worst > tolerance:
            exact_min_dev = best_possible_worst
            is_impossible = True
            reason = (
                f"Even with maximum cancellation across all {len(dims)} dimensions, forced count lower bound "
                f"produces deviation >= {best_possible_worst:.3f} > tolerance {tolerance:.3f}."
            )

    # Exact per-dimension-tier Pigeonhole bound:
    # Under balanced [floor(N/k), ceil(N/k)] column counts, any tier value t appearing m_tier
    # times in dimension j MUST appear in at least `base * m_tier + max(0, rem - (k - m_tier))`
    # students. If fewer valid combinations exist in the remaining dimensions within
    # [min_mean - tolerance, max_mean + tolerance], no valid allocation exists.
    if not is_impossible:
        for j, d in enumerate(dims):
            k = len(d.values)
            base, rem = divmod(n, k)
            t_vals = Counter(dv.tier for dv in d.values)
            if len(t_vals) == 1 and base * k < 1:
                continue
            dp_rest: Dict[float, int] = {0.0: 1}
            for l, dl in enumerate(dims):
                if l == j:
                    continue
                tc = Counter(dv.tier for dv in dl.values)
                nxt_rest: Dict[float, int] = {}
                for s, sc in dp_rest.items():
                    for tv, c in tc.items():
                        key = round(s + tv, 6)
                        nxt_rest[key] = nxt_rest.get(key, 0) + sc * c
                dp_rest = nxt_rest

            hi_limit = max_mean + tolerance + 1e-6
            lo_limit = min_mean - tolerance - 1e-6
            for tv, m_tier in t_vals.items():
                min_forced = base * m_tier + max(0, rem - (k - m_tier))
                if min_forced <= 0:
                    continue
                valid_rest = sum(
                    cnt for s, cnt in dp_rest.items() if lo_limit <= (s + tv) <= hi_limit
                )
                max_valid = m_tier * valid_rest
                if min_forced > max_valid:
                    is_impossible = True
                    reason = (
                        f"Per-value pigeonhole bound: dimension '{d.name}' tier {tv:g} requires at least "
                        f"{min_forced} rows under balanced counts, but only {max_valid} valid combinations "
                        f"exist within [{lo_limit:.3f}, {hi_limit:.3f}]."
                    )
                    break
            if is_impossible:
                break
    # Even when individual value tiers look cancellable, if more than `skip = capacity - n`
    # tuples in the Cartesian product fall outside `[min_mean - tolerance, max_mean + tolerance]`,
    # ANY subset of size N must contain at least one violating tuple.
    if not is_impossible:
        cap = math.prod(len(d.values) for d in dims)
        skip = cap - n
        if skip < cap:
            dp: Dict[float, int] = {0.0: 1}
            for d in dims:
                t_counts = Counter(dv.tier for dv in d.values)
                nxt: Dict[float, int] = {}
                for s, sc in dp.items():
                    for t, tc in t_counts.items():
                        key = round(s + t, 6)
                        nxt[key] = nxt.get(key, 0) + sc * tc
                dp = nxt
            hi_limit = max_mean + tolerance + 1e-6
            lo_limit = min_mean - tolerance - 1e-6
            forbidden_cnt = sum(cnt for s, cnt in dp.items() if s > hi_limit or s < lo_limit)
            if forbidden_cnt > skip:
                is_impossible = True
                # Compute tightest guaranteed violation depth among unavoidable extreme tuples
                hi_rem = skip
                worst_forced_hi = 0.0
                for s in sorted((sv for sv in dp if sv > hi_limit), reverse=True):
                    if dp[s] > hi_rem:
                        worst_forced_hi = round(s - max_mean, 3)
                        break
                    hi_rem -= dp[s]
                lo_rem = skip
                worst_forced_lo = 0.0
                for s in sorted(sv for sv in dp if sv < lo_limit):
                    if dp[s] > lo_rem:
                        worst_forced_lo = round(min_mean - s, 3)
                        break
                    lo_rem -= dp[s]
                if max(worst_forced_hi, worst_forced_lo) > tolerance:
                    exact_min_dev = max(worst_forced_hi, worst_forced_lo)
                    reason = (
                        f"Pigeonhole bound: {forbidden_cnt} combinations in universe ({cap}) lie outside "
                        f"[{lo_limit:.3f}, {hi_limit:.3f}], exceeding maximum skippable count {skip} (N={n})."
                    )

    return {
        "tolerance": tolerance,
        "internal_target": internal_target,
        "min_mean": min_mean,
        "max_mean": max_mean,
        "varying_dims_count": len(varying_dims),
        "exact_min_dev": exact_min_dev,
        "is_impossible": is_impossible,
        "reason": reason,
    }


class CapacityExceededError(ValueError):
    """Raised when the Cartesian product of dimension cardinalities is smaller than N."""

    def __init__(
        self,
        *,
        requested: int,
        capacity: int,
        smallest_dimensions: List[Dict[str, Any]],
        message: Optional[str] = None,
    ) -> None:
        self.requested = requested
        self.capacity = capacity
        self.smallest_dimensions = smallest_dimensions
        smallest_str = ", ".join(f"{d['name']} ({d['count']})" for d in smallest_dimensions)
        default_msg = (
            f"Dimension combination capacity ({capacity}) is smaller than requested students ({requested}). "
            f"Expand the smallest dimension(s): {smallest_str}."
        )
        super().__init__(message or default_msg)


def _normalize_dimensions(
    dimensions: Sequence[AssignmentDimension | Dict[str, Any]],
) -> List[AssignmentDimension]:
    if not dimensions:
        raise ValueError("At least one personalisation dimension is required.")

    normalized: List[AssignmentDimension] = []
    seen_dim_names: set[str] = set()

    for idx, dim in enumerate(dimensions):
        if isinstance(dim, AssignmentDimension):
            name = dim.name.strip()
            raw_vals = list(dim.values)
        elif isinstance(dim, dict):
            name = str(dim.get("name") or f"Dimension {idx + 1}").strip()
            raw_vals = list(dim.get("values") or [])
        else:
            raise TypeError(f"Unsupported dimension type: {type(dim)}")

        if not name:
            raise ValueError(f"Dimension at index {idx} has an empty name.")
        if name in seen_dim_names:
            raise ValueError(f"Duplicate dimension name: {name}")
        seen_dim_names.add(name)

        if not raw_vals:
            raise ValueError(f"Dimension '{name}' has no values.")

        deduped_vals: List[DimensionValue] = []
        seen_vals: set[str] = set()
        for v in raw_vals:
            if isinstance(v, DimensionValue):
                val_str = v.value.strip()
                tier = float(v.tier)
            elif isinstance(v, dict):
                val_str = str(v.get("value") or "").strip()
                diff_label = str(v.get("difficulty") or "").strip().lower()
                if "tier" in v and v["tier"] is not None:
                    tier = float(v["tier"])
                else:
                    tier = {"easy": 1.0, "medium": 2.0, "hard": 3.0}.get(diff_label, 1.0)
            else:
                val_str = str(v).strip()
                tier = 1.0
            if not val_str:
                continue
            if val_str not in seen_vals:
                seen_vals.add(val_str)
                deduped_vals.append(DimensionValue(value=val_str, tier=tier))

        if not deduped_vals:
            raise ValueError(f"Dimension '{name}' has no non-empty values.")

        normalized.append(AssignmentDimension(name=name, values=tuple(deduped_vals)))

    return normalized


def _compute_tuple_hash(ordered_values: Dict[str, str]) -> str:
    payload = json.dumps(ordered_values, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _hamming_distance(a: Tuple[str, ...], b: Tuple[str, ...]) -> int:
    return sum(1 for x, y in zip(a, b) if x != y)


def _pair_cost(rows: List[List[str]], idx: int) -> int:
    """Weighted penalty emphasizing larger minimum and total adjacent Hamming distance."""
    n = len(rows)
    dims = len(rows[0])
    cost = 0
    for left, right in ((idx - 1, idx), (idx, idx + 1)):
        if 0 <= left < right < n:
            d = sum(1 for j in range(dims) if rows[left][j] != rows[right][j])
            # Quadratic bonus for avoiding small Hamming distances between neighbors
            cost += (dims - d) * (dims - d)
    return cost


def _build_balanced_column_pools(
    dims: List[AssignmentDimension],
    total_students: int,
    rng: random.Random,
    *,
    prefer_balanced_remainder: bool = False,
) -> List[List[str]]:
    pools: List[List[str]] = []
    for d in dims:
        vals = [dv.value for dv in d.values]
        k = len(vals)
        base, rem = divmod(total_students, k)
        col: List[str] = []
        for val in vals:
            col.extend([val] * base)
        if rem > 0:
            if prefer_balanced_remainder:
                # Select `rem` distinct values keeping cumulative remainder sum closest to `rem * dim_mean`
                dim_mean = sum(dv.tier for dv in d.values) / k
                remaining = list(d.values)
                rng.shuffle(remaining)
                picked: List[DimensionValue] = []
                cur_sum = 0.0
                for step_r in range(1, rem + 1):
                    target_sum = step_r * dim_mean
                    best_idx = min(
                        range(len(remaining)),
                        key=lambda idx: abs((cur_sum + remaining[idx].tier) - target_sum),
                    )
                    chosen_dv = remaining.pop(best_idx)
                    picked.append(chosen_dv)
                    cur_sum += chosen_dv.tier
                col.extend(dv.value for dv in picked)
            else:
                extra = list(vals)
                rng.shuffle(extra)
                col.extend(extra[:rem])
        rng.shuffle(col)
        pools.append(col)
    return pools


def _rows_from_pools(pools: List[List[str]], total_students: int) -> List[List[str]]:
    num_dims = len(pools)
    return [[pools[j][i] for j in range(num_dims)] for i in range(total_students)]


def _eliminate_duplicates(
    rows: List[List[str]],
    rng: random.Random,
) -> bool:
    """In-place within-column swaps eliminating duplicate tuples while keeping column balance exact."""
    n = len(rows)
    num_dims = len(rows[0])
    counts: Counter[Tuple[str, ...]] = Counter(tuple(r) for r in rows)

    if len(counts) == n:
        return True

    max_attempts = max(400, n * num_dims * 8)
    attempts = 0
    partner_scan_limit = n if n <= 250 else 96
    # Use a coprime stride instead of O(N) list allocations/shuffles per duplicate row.
    prime_steps = [s for s in (17, 31, 53, 79, 97, 131) if math.gcd(s, n) == 1] or [1]

    while len(counts) < n and attempts < max_attempts:
        dup_indices = [i for i, r in enumerate(rows) if counts[tuple(r)] > 1]
        if not dup_indices:
            break
        rng.shuffle(dup_indices)
        progressed = False

        for d_idx, i in enumerate(dup_indices):
            if counts[tuple(rows[i])] <= 1:
                continue
            rot = (d_idx + attempts) % num_dims
            dim_order = list(range(rot, num_dims)) + list(range(0, rot))
            start_off = rng.randrange(n)
            step = prime_steps[d_idx % len(prime_steps)]

            best_swap: Optional[Tuple[int, int]] = None
            for j in dim_order:
                for step_k in range(partner_scan_limit):
                    m = (start_off + step_k * step) % n
                    if m == i or rows[i][j] == rows[m][j]:
                        continue
                    attempts += 1
                    t_i_old = tuple(rows[i])
                    t_m_old = tuple(rows[m])

                    cand_i = list(rows[i])
                    cand_m = list(rows[m])
                    cand_i[j], cand_m[j] = cand_m[j], cand_i[j]
                    t_i_new = tuple(cand_i)
                    t_m_new = tuple(cand_m)

                    if t_i_new == t_m_new:
                        continue
                    i_free = counts[t_i_new] == 0
                    m_free = counts[t_m_new] == 0
                    m_was_unique = counts[t_m_old] == 1
                    if i_free and (m_free or not m_was_unique):
                        best_swap = (j, m)
                        break
                if best_swap is not None:
                    break

            if best_swap is not None:
                j, m = best_swap
                t_i_old = tuple(rows[i])
                t_m_old = tuple(rows[m])
                rows[i][j], rows[m][j] = rows[m][j], rows[i][j]
                t_i_new = tuple(rows[i])
                t_m_new = tuple(rows[m])
                counts[t_i_old] -= 1
                if counts[t_i_old] == 0:
                    del counts[t_i_old]
                counts[t_m_old] -= 1
                if counts[t_m_old] == 0:
                    del counts[t_m_old]
                counts[t_i_new] += 1
                counts[t_m_new] += 1
                progressed = True

        if not progressed:
            break

    return len(counts) == n


class _BacktrackBudgetExhausted(Exception):
    pass


def _exact_balanced_fill_fallback(
    dims: List[AssignmentDimension],
    pools: List[List[str]],
    rng: random.Random,
    *,
    max_nodes: int = 25_000,
) -> List[List[str]]:
    """
    Bounded, pruned fallback for tight capacities where random column swaps hit local blocks.
    1. Exact-capacity shortcut (n == capacity -> return shuffled full product).
    2. Deficit-guided greedy construction across 24 randomized passes.
    3. Forward-checked backtracking strictly bounded by `max_nodes` (guaranteed fast termination).
    """
    n = len(pools[0])
    num_dims = len(dims)
    capacity = math.prod(len(d.values) for d in dims)
    quotas = [Counter(pools[j]) for j in range(num_dims)]

    if capacity <= 20_000:
        all_combos = [list(combo) for combo in itertools.product(*([dv.value for dv in d.values] for d in dims))]
    else:
        # Large space (> 20k) fallback: build pool of candidate unique tuples respecting quotas
        all_combos = []
        seen_c: set[Tuple[str, ...]] = set()
        val_lists = [[dv.value for dv in d.values] for d in dims]
        while len(all_combos) < min(capacity, 5000):
            cand = tuple(rng.choice(vl) for vl in val_lists)
            if cand not in seen_c:
                seen_c.add(cand)
                all_combos.append(list(cand))

    # 1. Exact capacity shortcut: all tuples must be used once when n == capacity
    if n == capacity and len(all_combos) == n:
        # Ensure pool quotas match exact Cartesian product counts
        expected_q = [{dv.value: n // len(d.values) for dv in d.values} for d in dims]
        if all(all(quotas[j][v] == expected_q[j][v] for v in expected_q[j]) for j in range(num_dims)):
            rng.shuffle(all_combos)
            return all_combos

    # 2. Fast deficit-guided greedy selector (O(M) per pass)
    for g_try in range(24):
        rem_q = [Counter(q) for q in quotas]
        if g_try == 0:
            # Prefer scarce/high-quota tuples deterministically first
            cands = sorted(
                all_combos,
                key=lambda c: sum(quotas[j][c[j]] for j in range(num_dims)),
                reverse=True,
            )
        else:
            cands = list(all_combos)
            rng.shuffle(cands)
            cands.sort(
                key=lambda c: sum(rem_q[j][c[j]] for j in range(num_dims)) + rng.random() * 0.6,
                reverse=True,
            )

        selected_g: List[List[str]] = []
        for cand in cands:
            if all(rem_q[j][cand[j]] > 0 for j in range(num_dims)):
                selected_g.append(cand)
                for j in range(num_dims):
                    rem_q[j][cand[j]] -= 1
                if len(selected_g) == n:
                    return selected_g

    # 3. Bounded, forward-checked backtracking (only when Cartesian list is small enough for exact pruning)
    if len(all_combos) > 5000:
        raise RuntimeError(
            f"Failed to find duplicate-free balanced allocation for N={n}, capacity={capacity}."
        )

    cands_bt = list(all_combos)
    rng.shuffle(cands_bt)
    cands_bt.sort(key=lambda c: sum(quotas[j][c[j]] for j in range(num_dims)), reverse=True)
    m_len = len(cands_bt)

    avail: List[Counter[str]] = [Counter() for _ in range(num_dims)]
    for cand in cands_bt:
        for j in range(num_dims):
            avail[j][cand[j]] += 1

    remaining_quotas = [Counter(q) for q in quotas]
    selected: List[List[str]] = []
    nodes_visited = 0

    def _feasible_suffix(rem_slots: int, start_idx: int) -> bool:
        if m_len - start_idx < rem_slots:
            return False
        for j in range(num_dims):
            rq = remaining_quotas[j]
            av = avail[j]
            for val, need in rq.items():
                if need > 0 and av[val] < need:
                    return False
        return True

    def backtrack(pos: int, start_idx: int) -> bool:
        nonlocal nodes_visited
        if pos == n:
            return True
        rem_slots = n - pos
        if not _feasible_suffix(rem_slots, start_idx):
            return False

        nodes_visited += 1
        if nodes_visited >= max_nodes:
            raise _BacktrackBudgetExhausted()

        skipped: List[int] = []
        limit = m_len - rem_slots + 1
        found = False
        for c_idx in range(start_idx, limit):
            cand = cands_bt[c_idx]
            # Remove cand from remaining suffix availability as we consider/pass it
            for j in range(num_dims):
                avail[j][cand[j]] -= 1
            skipped.append(c_idx)

            if all(remaining_quotas[j][cand[j]] > 0 for j in range(num_dims)):
                for j in range(num_dims):
                    remaining_quotas[j][cand[j]] -= 1
                selected.append(cand)
                if backtrack(pos + 1, c_idx + 1):
                    found = True
                    break
                selected.pop()
                for j in range(num_dims):
                    remaining_quotas[j][cand[j]] += 1

            # Quick prune check: if skipping cand starved a mandatory quota, abort loop early
            starved = False
            for j in range(num_dims):
                need = remaining_quotas[j][cand[j]]
                if need > 0 and avail[j][cand[j]] < need:
                    starved = True
                    break
            if starved:
                break

        if not found:
            for c_idx in skipped:
                cand = cands_bt[c_idx]
                for j in range(num_dims):
                    avail[j][cand[j]] += 1
        return found

    try:
        if backtrack(0, 0):
            return selected
    except _BacktrackBudgetExhausted:
        raise RuntimeError(
            f"Duplicate-free balanced search hit deterministic node budget ({max_nodes}) for N={n}, capacity={capacity}."
        )

    raise RuntimeError(
        f"Failed to find duplicate-free balanced allocation for N={n}, capacity={capacity}."
    )


def _balance_student_tiers(
    rows: List[List[str]],
    tier_lookup: List[Dict[str, float]],
    rng: random.Random,
    *,
    passes: int = 16,
    target_stop: float = 0.45,
    internal_target: Optional[float] = None,
) -> None:
    """Reduce per-student total tier variance via pairwise, 2-column, and 3-way cyclic swaps preserving uniqueness."""
    n = len(rows)
    if n < 2:
        return
    num_dims = len(rows[0])
    varying_dims = [j for j in range(num_dims) if len(set(tier_lookup[j].values())) > 1]
    if len(varying_dims) < 2:
        # When <= 1 dimension varies in tier, no column-preserving permutation can change the tier multiset.
        return

    row_tiers = [sum(tier_lookup[j][rows[i][j]] for j in range(num_dims)) for i in range(n)]
    mean_tier = sum(row_tiers) / n
    seen = {tuple(r) for r in rows}

    def _try_pair_swap(i: int, m: int, j: int) -> bool:
        if m == i:
            return False
        vi = rows[i][j]
        vm = rows[m][j]
        if vi == vm:
            return False
        delta = tier_lookup[j][vm] - tier_lookup[j][vi]
        if delta == 0.0:
            return False
        di = row_tiers[i] - mean_tier
        dm = row_tiers[m] - mean_tier
        # Exact algebraic equivalence to (di + delta)^2 + (dm - delta)^2 < di^2 + dm^2
        if delta * (delta + di - dm) >= -1e-6:
            return False
        new_ti = row_tiers[i] + delta
        new_tm = row_tiers[m] - delta
        before_max = max(abs(di), abs(dm))
        after_max = max(abs(new_ti - mean_tier), abs(new_tm - mean_tier))
        if after_max > before_max + 1e-6:
            return False
        old_i = tuple(rows[i])
        old_m = tuple(rows[m])
        cand_i = list(rows[i])
        cand_m = list(rows[m])
        cand_i[j], cand_m[j] = vm, vi
        new_i = tuple(cand_i)
        new_m = tuple(cand_m)
        if new_i == new_m or new_i in seen or new_m in seen:
            return False
        seen.remove(old_i)
        seen.remove(old_m)
        seen.add(new_i)
        seen.add(new_m)
        rows[i][j], rows[m][j] = vm, vi
        row_tiers[i] = new_ti
        row_tiers[m] = new_tm
        return True

    def _try_double_col_swap(i: int, m: int, j1: int, j2: int) -> bool:
        if m == i or rows[i][j1] == rows[m][j1] or rows[i][j2] == rows[m][j2]:
            return False
        d1 = tier_lookup[j1][rows[m][j1]] - tier_lookup[j1][rows[i][j1]]
        d2 = tier_lookup[j2][rows[m][j2]] - tier_lookup[j2][rows[i][j2]]
        delta = d1 + d2
        new_ti = row_tiers[i] + delta
        new_tm = row_tiers[m] - delta
        before_max = max(abs(row_tiers[i] - mean_tier), abs(row_tiers[m] - mean_tier))
        after_max = max(abs(new_ti - mean_tier), abs(new_tm - mean_tier))
        before_sq = (row_tiers[i] - mean_tier) ** 2 + (row_tiers[m] - mean_tier) ** 2
        after_sq = (new_ti - mean_tier) ** 2 + (new_tm - mean_tier) ** 2
        if after_max > before_max + 1e-6 or after_sq >= before_sq - 1e-6:
            return False
        old_i = tuple(rows[i])
        old_m = tuple(rows[m])
        cand_i = list(rows[i])
        cand_m = list(rows[m])
        cand_i[j1], cand_m[j1] = cand_m[j1], cand_i[j1]
        cand_i[j2], cand_m[j2] = cand_m[j2], cand_i[j2]
        new_i = tuple(cand_i)
        new_m = tuple(cand_m)
        if new_i == new_m or new_i in seen or new_m in seen:
            return False
        seen.remove(old_i)
        seen.remove(old_m)
        seen.add(new_i)
        seen.add(new_m)
        rows[i][j1], rows[m][j1] = rows[m][j1], rows[i][j1]
        rows[i][j2], rows[m][j2] = rows[m][j2], rows[i][j2]
        row_tiers[i] = new_ti
        row_tiers[m] = new_tm
        return True

    def _try_three_way_swap(i: int, p: int, m: int, j: int) -> bool:
        """Rotate column j among 3 rows: i <- p <- m <- i while keeping exact column counts."""
        if len({i, p, m}) < 3:
            return False
        v_i, v_p, v_m = rows[i][j], rows[p][j], rows[m][j]
        if v_i == v_p == v_m:
            return False
        t_i_new = row_tiers[i] + (tier_lookup[j][v_p] - tier_lookup[j][v_i])
        t_p_new = row_tiers[p] + (tier_lookup[j][v_m] - tier_lookup[j][v_p])
        t_m_new = row_tiers[m] + (tier_lookup[j][v_i] - tier_lookup[j][v_m])
        b_max = max(abs(row_tiers[i] - mean_tier), abs(row_tiers[p] - mean_tier), abs(row_tiers[m] - mean_tier))
        a_max = max(abs(t_i_new - mean_tier), abs(t_p_new - mean_tier), abs(t_m_new - mean_tier))
        b_sq = (row_tiers[i] - mean_tier) ** 2 + (row_tiers[p] - mean_tier) ** 2 + (row_tiers[m] - mean_tier) ** 2
        a_sq = (t_i_new - mean_tier) ** 2 + (t_p_new - mean_tier) ** 2 + (t_m_new - mean_tier) ** 2
        if a_max > b_max + 1e-6 or a_sq >= b_sq - 1e-6:
            return False
        old_i, old_p, old_m = tuple(rows[i]), tuple(rows[p]), tuple(rows[m])
        cand_i, cand_p, cand_m = list(rows[i]), list(rows[p]), list(rows[m])
        cand_i[j], cand_p[j], cand_m[j] = v_p, v_m, v_i
        new_i, new_p, new_m = tuple(cand_i), tuple(cand_p), tuple(cand_m)
        if len({new_i, new_p, new_m}) < 3:
            return False
        outs = {old_i, old_p, old_m}
        for nt in (new_i, new_p, new_m):
            if nt in seen and nt not in outs:
                return False
        seen.remove(old_i); seen.remove(old_p); seen.remove(old_m)
        seen.add(new_i); seen.add(new_p); seen.add(new_m)
        rows[i][j], rows[p][j], rows[m][j] = v_p, v_m, v_i
        row_tiers[i], row_tiers[p], row_tiers[m] = t_i_new, t_p_new, t_m_new
        return True

    dim_pairs = list(itertools.combinations(varying_dims, 2))
    stagnant_passes = 0
    effective_stop = internal_target if internal_target is not None else target_stop
    polish_left = 1
    k_dims = len(varying_dims)

    for pass_idx in range(passes):
        order = sorted(range(n), key=lambda idx: abs(row_tiers[idx] - mean_tier), reverse=True)
        cur_worst = abs(row_tiers[order[0]] - mean_tier)
        if cur_worst <= target_stop:
            break
        in_polish = cur_worst <= effective_stop
        if in_polish:
            if polish_left <= 0:
                break
            polish_left -= 1

        asc_by_tier = sorted(range(n), key=lambda idx: row_tiers[idx])
        desc_by_tier = asc_by_tier[::-1]
        tier_improved = False
        unblocked_any = False
        expensive_probes_left = 0 if in_polish else 4

        row_limit = min(n, 24) if in_polish else min(n, 48)
        rot = pass_idx % k_dims
        dim_ord = varying_dims[rot:] + varying_dims[:rot]

        for i in order[:row_limit]:
            dev_i = abs(row_tiers[i] - mean_tier)
            if in_polish:
                if dev_i <= target_stop:
                    break
            elif dev_i <= effective_stop:
                break

            opp_full = asc_by_tier if row_tiers[i] > mean_tier else desc_by_tier
            if n <= 120:
                partner_candidates = opp_full
            else:
                tail_n = n - 40
                step = max(1, tail_n // 56)
                partner_candidates = opp_full[:40] + opp_full[40::step][:56]

            improved = False
            di_val = row_tiers[i] - mean_tier
            row_i = rows[i]
            old_i: Optional[Tuple[str, ...]] = None
            for j in dim_ord:
                tl_j = tier_lookup[j]
                vi = row_i[j]
                t_ij = tl_j[vi]
                for m in partner_candidates:
                    if m == i:
                        continue
                    vm = rows[m][j]
                    if vm == vi:
                        continue
                    delta = tl_j[vm] - t_ij
                    if delta == 0.0:
                        continue
                    dm_val = row_tiers[m] - mean_tier
                    if delta * (delta + di_val - dm_val) >= -1e-6:
                        continue
                    new_ti = row_tiers[i] + delta
                    new_tm = row_tiers[m] - delta
                    before_max = abs(di_val) if abs(di_val) >= abs(dm_val) else abs(dm_val)
                    after_max = max(abs(new_ti - mean_tier), abs(new_tm - mean_tier))
                    if after_max > before_max + 1e-6:
                        continue
                    if old_i is None:
                        old_i = tuple(row_i)
                    old_m = tuple(rows[m])
                    cand_i = list(row_i)
                    cand_m = list(rows[m])
                    cand_i[j], cand_m[j] = vm, vi
                    new_i = tuple(cand_i)
                    new_m = tuple(cand_m)
                    if new_i == new_m or new_i in seen or new_m in seen:
                        continue
                    seen.remove(old_i)
                    seen.remove(old_m)
                    seen.add(new_i)
                    seen.add(new_m)
                    row_i[j], rows[m][j] = vm, vi
                    row_tiers[i] = new_ti
                    row_tiers[m] = new_tm
                    improved = True
                    tier_improved = True
                    break
                if improved:
                    break

            # Try 2-column joint swap & 3-way cyclic swap ONLY on top stuck outliers (bounded budget)
            if not improved and expensive_probes_left > 0:
                expensive_probes_left -= 1
                if dim_pairs:
                    sub_partners = partner_candidates[: min(len(partner_candidates), 40)]
                    for j1, j2 in dim_pairs:
                        for m in sub_partners:
                            if _try_double_col_swap(i, m, j1, j2):
                                improved = True
                                tier_improved = True
                                break
                        if improved:
                            break

                if not improved and n >= 3:
                    opp_top = opp_full[: min(6, n)]
                    mid_start = max(0, n // 2 - 2)
                    third_pool = opp_top[:4] + asc_by_tier[mid_start : min(n, mid_start + 5)]
                    for j in dim_ord:
                        tl_j = tier_lookup[j]
                        vi = row_i[j]
                        t_ij = tl_j[vi]
                        for p in opp_top:
                            if p == i:
                                continue
                            vp = rows[p][j]
                            if vp == vi:
                                continue
                            dt_i = tl_j[vp] - t_ij
                            if abs(di_val + dt_i) >= dev_i - 1e-6:
                                continue
                            for m in third_pool:
                                if m == p or m == i or rows[m][j] == vp:
                                    continue
                                if _try_three_way_swap(i, p, m, j):
                                    improved = True
                                    tier_improved = True
                                    break
                            if improved:
                                break
                        if improved:
                            break

            # Unblock an outlier row stuck behind tuple collisions via a zero-tier-delta swap
            # across ANY dimension (especially non-varying dims which change tuple key with 0 tier delta)
            if not improved and not tier_improved and stagnant_passes < 2 and dev_i > effective_stop:
                unblocked = False
                unblock_step = max(1, n // 24)
                all_rot = pass_idx % num_dims
                # Prioritize non-varying dims first (guaranteed 0 delta across all values)
                non_var = [d_idx for d_idx in range(num_dims) if d_idx not in varying_dims]
                unblock_dims = non_var + list(dim_ord)
                if all_rot and len(unblock_dims) > 1:
                    r_off = all_rot % len(unblock_dims)
                    unblock_dims = unblock_dims[r_off:] + unblock_dims[:r_off]
                for j in unblock_dims:
                    tl_j = tier_lookup[j]
                    vi = row_i[j]
                    t_ij = tl_j[vi]
                    for m in range(pass_idx % unblock_step, n, unblock_step):
                        if m == i or rows[m][j] == vi:
                            continue
                        if abs(tl_j[rows[m][j]] - t_ij) > 1e-6:
                            continue
                        if old_i is None:
                            old_i = tuple(row_i)
                        old_m = tuple(rows[m])
                        cand_i = list(row_i)
                        cand_m = list(rows[m])
                        cand_i[j], cand_m[j] = cand_m[j], cand_i[j]
                        new_i = tuple(cand_i)
                        new_m = tuple(cand_m)
                        if new_i != new_m and new_i not in seen and new_m not in seen:
                            seen.remove(old_i)
                            seen.remove(old_m)
                            seen.add(new_i)
                            seen.add(new_m)
                            row_i[j], rows[m][j] = rows[m][j], row_i[j]
                            unblocked_any = True
                            unblocked = True
                            break
                    if unblocked:
                        break

        if tier_improved:
            stagnant_passes = 0
        elif unblocked_any and stagnant_passes < 2:
            stagnant_passes += 1
        else:
            break


def _maximize_neighbor_distances(
    rows: List[List[str]],
    rng: random.Random,
    *,
    passes: int = 3,
    tier_lookup: Optional[List[Dict[str, float]]] = None,
    max_tier_dev: Optional[float] = None,
) -> None:
    """Run O(1)-delta local within-column swaps improving neighbor Hamming distance while preserving uniqueness & tier fairness."""
    n = len(rows)
    if n < 2:
        return
    num_dims = len(rows[0])
    seen = {tuple(r) for r in rows}
    row_tiers = (
        [sum(tier_lookup[j][rows[i][j]] for j in range(num_dims)) for i in range(n)]
        if tier_lookup
        else None
    )
    mean_tier = (sum(row_tiers) / n) if row_tiers else 0.0
    cur_worst_dev = max((abs(t - mean_tier) for t in row_tiers), default=0.0) if row_tiers else 0.0
    strict_ceiling = float(max_tier_dev) if max_tier_dev is not None else cur_worst_dev

    # Precompute adjacent Hamming distances ham[i] = dist(rows[i], rows[i+1])
    ham = [sum(1 for col in range(num_dims) if rows[i][col] != rows[i + 1][col]) for i in range(n - 1)]

    def _edge_cost(idx: int) -> int:
        c = 0
        if idx > 0:
            x = num_dims - ham[idx - 1]
            c += x * x
        if idx < n - 1:
            x = num_dims - ham[idx]
            c += x * x
        return c

    def _new_edge_cost(idx: int, col: int, new_val: str, old_val: str) -> Tuple[int, int, int]:
        dl = 0
        dr = 0
        c = 0
        if idx > 0:
            lv = rows[idx - 1][col]
            dl = (1 if lv != new_val else 0) - (1 if lv != old_val else 0)
            x = num_dims - (ham[idx - 1] + dl)
            c += x * x
        if idx < n - 1:
            rv = rows[idx + 1][col]
            dr = (1 if new_val != rv else 0) - (1 if old_val != rv else 0)
            x = num_dims - (ham[idx] + dr)
            c += x * x
        return c, dl, dr

    for _ in range(passes):
        indices = list(range(n))
        rng.shuffle(indices)
        for i in indices:
            cost_i_before = _edge_cost(i)
            if cost_i_before == 0:
                continue

            dim_order = list(range(num_dims))
            rng.shuffle(dim_order)
            partner_candidates = [rng.randrange(n) for _ in range(min(n, 24))]
            swapped_i = False

            for j in dim_order:
                vi = rows[i][j]
                for m in partner_candidates:
                    if abs(m - i) <= 1 or vi == rows[m][j]:
                        continue
                    vm = rows[m][j]
                    if row_tiers is not None and tier_lookup is not None:
                        delta = tier_lookup[j][vm] - tier_lookup[j][vi]
                        new_dev = max(abs(row_tiers[i] + delta - mean_tier), abs(row_tiers[m] - delta - mean_tier))
                        old_dev = max(abs(row_tiers[i] - mean_tier), abs(row_tiers[m] - mean_tier))
                        allowed = strict_ceiling if old_dev <= strict_ceiling else old_dev
                        if new_dev > allowed + 1e-6:
                            continue

                    before = _edge_cost(i) + _edge_cost(m)
                    ci_after, il_d, ir_d = _new_edge_cost(i, j, vm, vi)
                    cm_after, ml_d, mr_d = _new_edge_cost(m, j, vi, vm)
                    if ci_after + cm_after >= before:
                        continue

                    old_i = tuple(rows[i])
                    old_m = tuple(rows[m])
                    cand_i = list(rows[i])
                    cand_m = list(rows[m])
                    cand_i[j] = vm
                    cand_m[j] = vi
                    new_i = tuple(cand_i)
                    new_m = tuple(cand_m)
                    if new_i == new_m or new_i in seen or new_m in seen:
                        continue

                    seen.remove(old_i)
                    seen.remove(old_m)
                    seen.add(new_i)
                    seen.add(new_m)
                    rows[i][j] = vm
                    rows[m][j] = vi
                    if i > 0:
                        ham[i - 1] += il_d
                    if i < n - 1:
                        ham[i] += ir_d
                    if m > 0:
                        ham[m - 1] += ml_d
                    if m < n - 1:
                        ham[m] += mr_d
                    if row_tiers is not None and tier_lookup is not None:
                        delta = tier_lookup[j][vm] - tier_lookup[j][vi]
                        row_tiers[i] += delta
                        row_tiers[m] -= delta
                    swapped_i = True
                    break
                if swapped_i:
                    break


def _derive_restart_seeds(base_seed: int, count: int) -> List[int]:
    """Deterministically derive up to `count` distinct candidate seeds starting with `base_seed`."""
    seeds: List[int] = [int(base_seed)]
    seen: set[int] = {int(base_seed)}
    idx = 1
    while len(seeds) < count:
        digest = hashlib.sha256(f"{base_seed}:restart:{idx}".encode("utf-8")).digest()
        cand = (int.from_bytes(digest[:4], "big") % 2_147_483_646) + 1
        if cand not in seen:
            seen.add(cand)
            seeds.append(cand)
        idx += 1
    return seeds


def _run_single_allocation_seed(
    dims: List[AssignmentDimension],
    total_students: int,
    *,
    seed: int,
    prefer_balanced_remainder: bool,
    internal_target: float,
) -> Tuple[List[List[str]], float, int, float]:
    """Run one deterministic seed attempt returning `(rows, worst_dev, min_neighbor_diff, avg_neighbor_diff)`."""
    rng = random.Random(seed)
    pools = _build_balanced_column_pools(
        dims,
        total_students,
        rng,
        prefer_balanced_remainder=prefer_balanced_remainder,
    )
    rows: Optional[List[List[str]]] = None

    for retry in range(8):
        cand_rng = random.Random(f"{seed}:attempt:{retry}")
        cand_pools = [list(col) for col in pools]
        for col in cand_pools:
            cand_rng.shuffle(col)
        cand_rows = _rows_from_pools(cand_pools, total_students)
        if _eliminate_duplicates(cand_rows, cand_rng):
            rows = cand_rows
            break

    if rows is None:
        rows = _exact_balanced_fill_fallback(dims, pools, random.Random(f"{seed}:fallback"))

    tier_lookup: List[Dict[str, float]] = [
        {dv.value: dv.tier for dv in d.values} for d in dims
    ]
    _balance_student_tiers(
        rows,
        tier_lookup,
        random.Random(f"{seed}:tiers"),
        target_stop=round(min(0.85, internal_target * 0.75), 3),
        internal_target=internal_target,
    )

    tiers = [sum(tier_lookup[j][row[j]] for j in range(len(dims))) for row in rows]
    mean_tier = round(sum(tiers) / len(tiers), 3)
    worst_dev = round(max((abs(t - mean_tier) for t in tiers), default=0.0), 3)
    if len(rows) >= 2:
        ndiffs = [_hamming_distance(tuple(rows[i - 1]), tuple(rows[i])) for i in range(1, len(rows))]
        avg_nd = round(sum(ndiffs) / len(ndiffs), 3)
        min_nd = min(ndiffs)
    else:
        avg_nd = float(len(dims))
        min_nd = len(dims)
    return rows, worst_dev, min_nd, avg_nd


def allocate_student_tuples(
    dimensions: Sequence[AssignmentDimension | Dict[str, Any]],
    total_students: int,
    *,
    seed: int = 42,
    max_restarts: int = 20,
    fail_on_impossible: bool = False,
) -> AllocationResult:
    """
    Deterministically allocate `total_students` distinct personalised tuples across `dimensions`.
    Uses up to `max_restarts` derived seeds keeping the lowest tier deviation and stopping
    early once the stricter internal target (`0.8 * tolerance`) is met.
    If feasibility analysis proves the tier mix mathematically impossible, skips extra restarts
    (or raises `TierFeasibilityError` when `fail_on_impossible=True`).
    """
    if total_students < 1:
        raise ValueError("total_students must be a positive integer.")

    dims = _normalize_dimensions(dimensions)
    capacity = math.prod(len(d.values) for d in dims)

    if capacity < total_students:
        smallest = sorted(
            [{"name": d.name, "count": len(d.values)} for d in dims],
            key=lambda item: (item["count"], item["name"]),
        )
        raise CapacityExceededError(
            requested=total_students,
            capacity=capacity,
            smallest_dimensions=smallest,
        )

    feasibility = analyze_tier_feasibility(dims, total_students)
    tolerance = float(feasibility["tolerance"])
    internal_target = float(feasibility["internal_target"])
    tier_feasible = not bool(feasibility["is_impossible"])
    feasibility_reason = str(feasibility.get("reason") or "")

    if not tier_feasible and fail_on_impossible:
        raise TierFeasibilityError(feasibility)

    effective_restarts = max(1, int(max_restarts)) if tier_feasible else 1
    candidate_seeds = _derive_restart_seeds(int(seed), effective_restarts)

    best_score: Optional[Tuple[float, int, float]] = None
    best_payload: Optional[Tuple[List[List[str]], int, float, int, float, int]] = None
    exact_min_dev = feasibility.get("exact_min_dev")
    early_stop_target = (
        min(tolerance, max(internal_target, float(exact_min_dev) + 0.03))
        if (exact_min_dev is not None and float(exact_min_dev) <= tolerance)
        else internal_target
    )

    for restart_idx, cand_seed in enumerate(candidate_seeds, start=1):
        cand_rows, worst_dev, min_nd, avg_nd = _run_single_allocation_seed(
            dims,
            total_students,
            seed=cand_seed,
            prefer_balanced_remainder=(restart_idx % 2 == 1),
            internal_target=internal_target,
        )
        score = (worst_dev, -min_nd, -avg_nd)
        if best_score is None or score < best_score:
            best_score = score
            best_payload = (cand_rows, cand_seed, worst_dev, min_nd, avg_nd, restart_idx)
        if worst_dev <= early_stop_target + 1e-6:
            break

    assert best_payload is not None
    rows, used_seed, best_worst_dev, min_neighbor_diff, avg_neighbor_diff, restarts_used = best_payload

    tier_lookup: List[Dict[str, float]] = [
        {dv.value: dv.tier for dv in d.values} for d in dims
    ]
    # Run neighbor Hamming polishing ONLY once on the final chosen solution, strictly bounded within tier ceiling
    _maximize_neighbor_distances(
        rows,
        random.Random(f"{used_seed}:neighbors"),
        tier_lookup=tier_lookup,
        max_tier_dev=internal_target,
    )
    if len(rows) >= 2:
        ndiffs = [_hamming_distance(tuple(rows[i - 1]), tuple(rows[i])) for i in range(1, len(rows))]
        avg_neighbor_diff = round(sum(ndiffs) / len(ndiffs), 3)
        min_neighbor_diff = min(ndiffs)
    tiers_final = [sum(tier_lookup[j][row[j]] for j in range(len(dims))) for row in rows]
    mean_final = round(sum(tiers_final) / len(tiers_final), 3)
    best_worst_dev = round(max((abs(t - mean_final) for t in tiers_final), default=0.0), 3)
    dim_names = [d.name for d in dims]

    slots: List[AllocatedSlot] = []
    per_dimension_counts: Dict[str, Dict[str, int]] = {
        d.name: {dv.value: 0 for dv in d.values} for d in dims
    }

    for idx, row in enumerate(rows):
        ordered_dict = {dim_names[j]: row[j] for j in range(len(dims))}
        for j, val in enumerate(row):
            per_dimension_counts[dim_names[j]][val] += 1
        diff_tier = round(sum(tier_lookup[j][val] for j, val in enumerate(row)), 3)
        slots.append(
            AllocatedSlot(
                index=idx,
                values=ordered_dict,
                tuple_key=tuple(row),
                tuple_hash=_compute_tuple_hash(ordered_dict),
                difficulty_tier=diff_tier,
            )
        )

    return AllocationResult(
        slots=slots,
        seed=used_seed,
        capacity=capacity,
        per_dimension_counts=per_dimension_counts,
        avg_neighbor_diff=avg_neighbor_diff,
        min_neighbor_diff=min_neighbor_diff,
        base_seed=int(seed),
        restarts_used=restarts_used,
        worst_tier_deviation=best_worst_dev,
        tier_tolerance=tolerance,
        internal_target=internal_target,
        tier_feasible=tier_feasible,
        feasibility_reason=feasibility_reason,
    )


def regenerate_student_tuple(
    existing_tuples: Sequence[Dict[str, str]],
    dimensions: Sequence[AssignmentDimension | Dict[str, Any]],
    *,
    target_index: int,
    seed: int = 42,
    target_tier: Optional[float] = None,
) -> AllocatedSlot:
    """
    Deterministically select a replacement unused tuple for `target_index` that preserves
    batch-wide uniqueness and minimizes difficulty-tier deviation from `target_tier`.
    """
    if target_index < 0 or target_index >= len(existing_tuples):
        raise IndexError(f"target_index {target_index} out of range for batch size {len(existing_tuples)}")

    dims = _normalize_dimensions(dimensions)
    capacity = math.prod(len(d.values) for d in dims)
    dim_names = [d.name for d in dims]
    tier_lookup = [{dv.value: dv.tier for dv in d.values} for d in dims]

    used_keys: set[Tuple[str, ...]] = {
        tuple(str(item.get(name, "")) for name in dim_names)
        for item in existing_tuples
    }

    if capacity <= len(used_keys):
        smallest = sorted(
            [{"name": d.name, "count": len(d.values)} for d in dims],
            key=lambda item: (item["count"], item["name"]),
        )
        raise CapacityExceededError(
            requested=len(used_keys) + 1,
            capacity=capacity,
            smallest_dimensions=smallest,
            message="No unused tuple remains in dimension space to regenerate this student.",
        )

    current_item = existing_tuples[target_index]
    current_tuple = tuple(str(current_item.get(name, "")) for name in dim_names)
    if target_tier is None:
        target_tier = sum(
            tier_lookup[j].get(current_tuple[j], 1.0)
            for j in range(len(dims))
        )

    n_total = len(existing_tuples)
    # Count remaining occurrences per dimension after removing target_index
    rem_counts: List[Counter[str]] = [Counter() for _ in dims]
    for idx, row_dict in enumerate(existing_tuples):
        if idx == target_index:
            continue
        for j, name in enumerate(dim_names):
            rem_counts[j][str(row_dict.get(name, ""))] += 1

    bounds = [
        (n_total // len(d.values), (n_total // len(d.values)) + (1 if n_total % len(d.values) else 0))
        for d in dims
    ]

    def _balance_penalty(combo: Tuple[str, ...]) -> int:
        pen = 0
        for j, d in enumerate(dims):
            lo, hi = bounds[j]
            for dv in d.values:
                cnt = rem_counts[j][dv.value] + (1 if dv.value == combo[j] else 0)
                if cnt < lo:
                    pen += lo - cnt
                elif cnt > hi:
                    pen += cnt - hi
        return pen

    rng = random.Random(f"{seed}:regen:{target_index}:{len(existing_tuples)}")
    candidates: List[Tuple[int, float, Tuple[str, ...]]] = []

    if capacity <= 2500:
        for combo in itertools.product(*([dv.value for dv in d.values] for d in dims)):
            if combo in used_keys:
                continue
            tier_val = sum(tier_lookup[j][combo[j]] for j in range(len(dims)))
            candidates.append((_balance_penalty(combo), abs(tier_val - target_tier), combo))
        rng.shuffle(candidates)
    else:
        seen_samples: set[Tuple[str, ...]] = set()
        # First sample values keeping each dimension inside [floor, ceil] bounds
        eligible_per_dim: List[List[str]] = []
        for j, d in enumerate(dims):
            _, hi = bounds[j]
            elig = [dv.value for dv in d.values if (rem_counts[j][dv.value] + 1) <= hi]
            eligible_per_dim.append(elig or [dv.value for dv in d.values])

        for _ in range(250):
            combo = tuple(rng.choice(eligible_per_dim[j]) for j in range(len(dims)))
            if combo in used_keys or combo in seen_samples:
                continue
            seen_samples.add(combo)
            tier_val = sum(tier_lookup[j][combo[j]] for j in range(len(dims)))
            candidates.append((_balance_penalty(combo), abs(tier_val - target_tier), combo))

        for _ in range(150):
            combo = tuple(rng.choice(d.values).value for d in dims)
            if combo in used_keys or combo in seen_samples:
                continue
            seen_samples.add(combo)
            tier_val = sum(tier_lookup[j][combo[j]] for j in range(len(dims)))
            candidates.append((_balance_penalty(combo), abs(tier_val - target_tier), combo))

        if not candidates:
            for combo in itertools.product(*([dv.value for dv in d.values] for d in dims)):
                if combo not in used_keys:
                    tier_val = sum(tier_lookup[j][combo[j]] for j in range(len(dims)))
                    candidates.append((_balance_penalty(combo), abs(tier_val - target_tier), combo))
                    if len(candidates) >= 32:
                        break

    if not candidates:
        raise RuntimeError("Could not find an unused replacement tuple.")

    candidates.sort(key=lambda triple: (triple[0], triple[1]))
    chosen = candidates[0][2]
    ordered_dict = {dim_names[j]: chosen[j] for j in range(len(dims))}
    chosen_tier = round(sum(tier_lookup[j][chosen[j]] for j in range(len(dims))), 3)

    return AllocatedSlot(
        index=target_index,
        values=ordered_dict,
        tuple_key=chosen,
        tuple_hash=_compute_tuple_hash(ordered_dict),
        difficulty_tier=chosen_tier,
    )


def classify_assignment_error(
    raw_error: Any,
    *,
    batch_status: str = "",
    stage: str = "",
) -> Tuple[str, str, str]:
    """
    Separate internal technical details from faculty-facing plain messages.
    Returns `(error_code, user_message, technical_detail)` where `user_message`
    never mentions internal terms like tier, tolerance, deviation, seed, or Div IDs.
    """
    tech = str(raw_error or "").strip()
    low = tech.lower()
    st_low = (batch_status or "").lower()
    stage_low = (stage or "").lower()

    if any(k in low for k in ("tier", "skew", "impossible", "pigeonhole", "fairness")):
        return (
            "DIFFICULTY_BALANCE_FAILED",
            "We couldn't balance the difficulty evenly across all students. Click Try again to assign a fresh balanced set.",
            tech,
        )
    if any(k in low for k in ("capacity", "combinations", "expand the smallest")):
        return (
            "NOT_ENOUGH_COMBINATIONS",
            "Not enough unique variations could be built for this class size. Try adding another topic or lowering the student count.",
            tech,
        )
    if any(k in low for k in ("rate limit", "429", "timeout", "timed out", "connection", "network", "quota", "groq")):
        return (
            "AI_SERVICE_TEMPORARY",
            "Our writing service hit a temporary limit or timeout. Click Try again to continue without losing your assignment plan.",
            tech,
        )
    if st_low == "design_failed" or stage_low == "design" or any(k in low for k in ("design", "parity", "rubric", "workload", "style")):
        return (
            "PLANNING_FAILED",
            "We couldn't finish planning the assignment structure cleanly. Click Try again or adjust your topic and question options.",
            tech,
        )
    if any(k in low for k in ("stalled", "restart", "interrupted")):
        return (
            "JOB_INTERRUPTED",
            "The background task was interrupted before finishing. Click Try again to resume from your saved progress.",
            tech,
        )
    if st_low in ("content_failed", "writing_assignments") or stage_low == "content":
        return (
            "WRITING_FAILED",
            "Some student sheets could not be finished cleanly. Click Try again to complete the remaining sheets.",
            tech,
        )
    return (
        "ASSIGNMENT_FAILED",
        "Something went wrong while creating the assignments. Click Try again or open Details for technical notes.",
        tech or "Assignment creation did not complete.",
    )
