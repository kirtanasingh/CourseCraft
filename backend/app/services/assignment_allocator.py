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
) -> List[List[str]]:
    pools: List[List[str]] = []
    for d in dims:
        vals = [dv.value for dv in d.values]
        k = len(vals)
        base, rem = divmod(total_students, k)
        col: List[str] = []
        for val in vals:
            col.extend([val] * base)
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

    max_attempts = max(200, n * num_dims * 4)
    attempts = 0

    while len(counts) < n and attempts < max_attempts:
        dup_indices = [i for i, r in enumerate(rows) if counts[tuple(r)] > 1]
        if not dup_indices:
            break
        rng.shuffle(dup_indices)
        progressed = False

        for i in dup_indices:
            if counts[tuple(rows[i])] <= 1:
                continue
            dim_order = list(range(num_dims))
            rng.shuffle(dim_order)
            partner_pool = list(range(n))
            rng.shuffle(partner_pool)

            best_swap: Optional[Tuple[int, int]] = None
            for j in dim_order:
                for m in partner_pool[: min(n, 48)]:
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

                    # Simulate updated duplicate multiplicity delta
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


def _exact_balanced_fill_fallback(
    dims: List[AssignmentDimension],
    pools: List[List[str]],
    rng: random.Random,
) -> List[List[str]]:
    """
    Deterministic fallback for very tight capacities where random column swaps hit local blocks.
    Enumerates the Cartesian space or samples balanced tuples respecting exact column quotas.
    """
    n = len(pools[0])
    num_dims = len(dims)
    quotas = [Counter(pools[j]) for j in range(num_dims)]

    all_combos = [list(combo) for combo in itertools.product(*([dv.value for dv in d.values] for d in dims))]
    rng.shuffle(all_combos)

    selected: List[List[str]] = []
    remaining_quotas = [Counter(q) for q in quotas]

    # Sort combos iteratively to consume scarce quota items without violating remaining feasibility
    def backtrack(pos: int, start_idx: int) -> bool:
        if pos == n:
            return True
        rem_slots = n - pos
        for c_idx in range(start_idx, len(all_combos)):
            cand = all_combos[c_idx]
            if not all(remaining_quotas[j][cand[j]] > 0 for j in range(num_dims)):
                continue
            for j in range(num_dims):
                remaining_quotas[j][cand[j]] -= 1
            # Every dimension must have sum(remaining_quotas[j]) == rem_slots - 1, automatically true
            selected.append(cand)
            if backtrack(pos + 1, c_idx + 1):
                return True
            selected.pop()
            for j in range(num_dims):
                remaining_quotas[j][cand[j]] += 1
        return False

    if len(all_combos) <= 5000 and backtrack(0, 0):
        return selected

    raise RuntimeError("Failed to find duplicate-free balanced allocation.")


def _balance_student_tiers(
    rows: List[List[str]],
    tier_lookup: List[Dict[str, float]],
    rng: random.Random,
    *,
    passes: int = 20,
) -> None:
    """Reduce per-student total tier variance via unique-preserving column swaps."""
    n = len(rows)
    if n < 2:
        return
    num_dims = len(rows[0])
    row_tiers = [sum(tier_lookup[j][rows[i][j]] for j in range(num_dims)) for i in range(n)]
    mean_tier = sum(row_tiers) / n
    seen = {tuple(r) for r in rows}

    for _ in range(passes):
        order = sorted(range(n), key=lambda idx: abs(row_tiers[idx] - mean_tier), reverse=True)
        improved_any = False
        for i in order:
            if abs(row_tiers[i] - mean_tier) <= 0.55:
                break
            # Scan opposite-side rows first so outliers converge rapidly even for large N
            opp = sorted(
                range(n),
                key=lambda m: (row_tiers[m] - mean_tier) if row_tiers[i] > mean_tier else -(row_tiers[m] - mean_tier),
            )
            partner_candidates = opp if n <= 250 else opp[:250]
            improved = False
            for j in range(num_dims):
                for m in partner_candidates:
                    if m == i or rows[i][j] == rows[m][j]:
                        continue
                    delta = tier_lookup[j][rows[m][j]] - tier_lookup[j][rows[i][j]]
                    new_ti = row_tiers[i] + delta
                    new_tm = row_tiers[m] - delta
                    before_max = max(abs(row_tiers[i] - mean_tier), abs(row_tiers[m] - mean_tier))
                    after_max = max(abs(new_ti - mean_tier), abs(new_tm - mean_tier))
                    before_sq = (row_tiers[i] - mean_tier) ** 2 + (row_tiers[m] - mean_tier) ** 2
                    after_sq = (new_ti - mean_tier) ** 2 + (new_tm - mean_tier) ** 2
                    if after_max > before_max + 1e-6 or after_sq >= before_sq - 1e-6:
                        continue

                    old_i = tuple(rows[i])
                    old_m = tuple(rows[m])
                    cand_i = list(rows[i])
                    cand_m = list(rows[m])
                    cand_i[j], cand_m[j] = cand_m[j], cand_i[j]
                    new_i = tuple(cand_i)
                    new_m = tuple(cand_m)
                    if new_i == new_m or new_i in seen or new_m in seen:
                        continue

                    seen.remove(old_i)
                    seen.remove(old_m)
                    seen.add(new_i)
                    seen.add(new_m)
                    rows[i][j], rows[m][j] = rows[m][j], rows[i][j]
                    row_tiers[i] = new_ti
                    row_tiers[m] = new_tm
                    improved = True
                    improved_any = True
                    break
                if improved:
                    break
            # Unblock an outlier row stuck behind tuple collisions via a zero-tier-delta column shuffle
            if not improved and abs(row_tiers[i] - mean_tier) > 1.05:
                for j in range(num_dims):
                    for m in [rng.randrange(n) for _ in range(min(n, 24))]:
                        if m == i or rows[i][j] == rows[m][j]:
                            continue
                        if abs(tier_lookup[j][rows[m][j]] - tier_lookup[j][rows[i][j]]) > 1e-6:
                            continue
                        old_i = tuple(rows[i])
                        old_m = tuple(rows[m])
                        cand_i = list(rows[i])
                        cand_m = list(rows[m])
                        cand_i[j], cand_m[j] = cand_m[j], cand_i[j]
                        new_i = tuple(cand_i)
                        new_m = tuple(cand_m)
                        if new_i != new_m and new_i not in seen and new_m not in seen:
                            seen.remove(old_i)
                            seen.remove(old_m)
                            seen.add(new_i)
                            seen.add(new_m)
                            rows[i][j], rows[m][j] = rows[m][j], rows[i][j]
                            improved_any = True
                            break
        if not improved_any:
            break


def _maximize_neighbor_distances(
    rows: List[List[str]],
    rng: random.Random,
    *,
    passes: int = 3,
    tier_lookup: Optional[List[Dict[str, float]]] = None,
) -> None:
    """Run local within-column swaps improving neighbor Hamming distance while preserving uniqueness & tier fairness."""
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

    for _ in range(passes):
        indices = list(range(n))
        rng.shuffle(indices)
        for i in indices:
            cur_cost_i = _pair_cost(rows, i)
            if cur_cost_i == 0:
                continue  # Already maximally distinct from both neighbors

            dim_order = list(range(num_dims))
            rng.shuffle(dim_order)
            partner_candidates = [rng.randrange(n) for _ in range(min(n, 24))]

            for j in dim_order:
                for m in partner_candidates:
                    if m == i or abs(m - i) <= 1 or rows[i][j] == rows[m][j]:
                        continue
                    if row_tiers is not None and tier_lookup is not None:
                        delta = tier_lookup[j][rows[m][j]] - tier_lookup[j][rows[i][j]]
                        new_dev = max(abs(row_tiers[i] + delta - mean_tier), abs(row_tiers[m] - delta - mean_tier))
                        old_dev = max(abs(row_tiers[i] - mean_tier), abs(row_tiers[m] - mean_tier))
                        if new_dev > max(1.0, cur_worst_dev, old_dev) + 1e-6:
                            continue

                    old_i = tuple(rows[i])
                    old_m = tuple(rows[m])
                    new_i_list = list(rows[i])
                    new_m_list = list(rows[m])
                    new_i_list[j], new_m_list[j] = new_m_list[j], new_i_list[j]
                    new_i = tuple(new_i_list)
                    new_m = tuple(new_m_list)

                    if new_i == new_m or new_i in seen or new_m in seen:
                        continue

                    before = _pair_cost(rows, i) + _pair_cost(rows, m)
                    rows[i][j], rows[m][j] = rows[m][j], rows[i][j]
                    after = _pair_cost(rows, i) + _pair_cost(rows, m)
                    if after < before:
                        seen.remove(old_i)
                        seen.remove(old_m)
                        seen.add(new_i)
                        seen.add(new_m)
                        if row_tiers is not None and tier_lookup is not None:
                            delta = tier_lookup[j][rows[i][j]] - tier_lookup[j][rows[m][j]]
                            row_tiers[i] += delta
                            row_tiers[m] -= delta
                        break
                    else:
                        rows[i][j], rows[m][j] = rows[m][j], rows[i][j]


def allocate_student_tuples(
    dimensions: Sequence[AssignmentDimension | Dict[str, Any]],
    total_students: int,
    *,
    seed: int = 42,
) -> AllocationResult:
    """
    Deterministically allocate `total_students` distinct personalised tuples across `dimensions`.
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

    rng = random.Random(seed)
    pools = _build_balanced_column_pools(dims, total_students, rng)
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
    _balance_student_tiers(rows, tier_lookup, random.Random(f"{seed}:tiers"))
    _maximize_neighbor_distances(rows, random.Random(f"{seed}:neighbors"), tier_lookup=tier_lookup)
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

    if len(slots) >= 2:
        neighbor_diffs = [
            _hamming_distance(slots[i - 1].tuple_key, slots[i].tuple_key)
            for i in range(1, len(slots))
        ]
        avg_neighbor_diff = round(sum(neighbor_diffs) / len(neighbor_diffs), 3)
        min_neighbor_diff = min(neighbor_diffs)
    else:
        avg_neighbor_diff = float(len(dims))
        min_neighbor_diff = len(dims)

    return AllocationResult(
        slots=slots,
        seed=seed,
        capacity=capacity,
        per_dimension_counts=per_dimension_counts,
        avg_neighbor_diff=avg_neighbor_diff,
        min_neighbor_diff=min_neighbor_diff,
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
