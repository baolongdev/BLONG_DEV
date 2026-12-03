"""Deterministic B0--B4 stance/acquisition decision core.

This module is deliberately independent of ROS and robot command publishers.
Callers supply the candidate generator, IK/collision evaluator, calibrated pose
samples, and the frozen B3/B4 scoring functions. The result is a decision record
(``execute``, ``acquire``, or ``stop``), never a motor command.

The policy names follow the current SAS draft:
  B0: geometric region
  B1: nominal bimanual feasibility
  B2: robust bimanual feasibility
  B3: robust plus uncertainty-driven acquisition
  B4: robust plus task-aware expected-terminal-cost acquisition

The score functions for B3/B4 are required arguments because their exact
equations/weights are not frozen in the local method contract. This prevents a
default or guessed score from being reported as the paper method.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Callable, Iterable, Literal, Optional, Sequence


Method = Literal["B0", "B1", "B2", "B3", "B4"]
DecisionKind = Literal["execute", "acquire", "stop"]


@dataclass(frozen=True)
class StanceCandidate:
    candidate_id: str
    distance_from_start_m: float
    inside_geometric_region: bool
    reachable: bool
    collision_free: bool


@dataclass(frozen=True)
class CandidateEvaluation:
    candidate_id: str
    # B1: both arms pass at the nominal object pose, with a common trajectory.
    nominal_bimanual_feasible: bool
    nominal_score: float
    # For B2--B4: one Boolean per fixed pose sample; True means both arms pass.
    sample_bimanual_feasible: tuple[bool, ...]


@dataclass(frozen=True)
class ObservationAction:
    action_id: str
    kind: str
    predicted_observation_available: bool
    predicted_visibility: Optional[float]
    predicted_uncertainty_reduction: Optional[float]
    predicted_feasibility_change: Optional[float]
    time_cost_s: float
    travel_cost_m: float


@dataclass(frozen=True)
class Decision:
    method: Method
    decision: DecisionKind
    reason: str
    candidate_id: Optional[str] = None
    action_id: Optional[str] = None
    nominal_score: Optional[float] = None
    empirical_feasibility: Optional[float] = None
    robust_lower_bound: Optional[float] = None
    acquisition_score: Optional[float] = None
    objective_id: Optional[str] = None

    def to_dict(self) -> dict:
        return asdict(self)


ScoreFunction = Callable[[ObservationAction], float]


def hoeffding_lower_bound(
    feasible_samples: Sequence[bool], *, candidate_count: int, delta: float
) -> float:
    """One-sided simultaneous Hoeffding lower bound from the paper equation.

    ``candidate_count`` is M, the fixed number of candidates, and ``delta`` is
    the allocated event-level failure probability. K is the fixed sample count.
    """
    if not feasible_samples:
        raise ValueError("robust evaluation requires at least one fixed pose sample")
    if candidate_count < 1:
        raise ValueError("candidate_count must be positive")
    if not 0.0 < delta < 1.0:
        raise ValueError("delta must be strictly between 0 and 1")
    empirical = sum(bool(value) for value in feasible_samples) / len(feasible_samples)
    radius = math.sqrt(math.log(candidate_count / delta) / (2.0 * len(feasible_samples)))
    return max(0.0, empirical - radius)


def _finite(value: float, name: str) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{name} must be finite")
    return result


def _candidate_maps(
    candidates: Sequence[StanceCandidate], evaluations: Sequence[CandidateEvaluation]
) -> tuple[dict[str, StanceCandidate], dict[str, CandidateEvaluation]]:
    if not candidates:
        raise ValueError("candidate set must be non-empty and fixed before evaluation")
    candidate_map = {item.candidate_id: item for item in candidates}
    evaluation_map = {item.candidate_id: item for item in evaluations}
    if len(candidate_map) != len(candidates):
        raise ValueError("candidate_id values must be unique")
    if len(evaluation_map) != len(evaluations):
        raise ValueError("each candidate must have exactly one evaluation")
    if set(candidate_map) != set(evaluation_map):
        raise ValueError("candidate and evaluation IDs must match exactly")
    return candidate_map, evaluation_map


def _best_action(
    actions: Sequence[ObservationAction],
    score_fn: ScoreFunction,
    *,
    maximize: bool,
    objective_id: str,
    remaining_views: int,
    remaining_time_s: float,
    remaining_travel_m: float,
) -> tuple[Optional[ObservationAction], Optional[float]]:
    if not objective_id.strip():
        raise ValueError("a frozen objective_id is required for acquisition scoring")
    if remaining_views <= 0:
        return None, None
    available = [
        action for action in actions
        if action.predicted_observation_available
        and action.time_cost_s >= 0.0 and action.travel_cost_m >= 0.0
        and action.time_cost_s <= remaining_time_s
        and action.travel_cost_m <= remaining_travel_m
    ]
    if not available:
        return None, None
    scored = [(_finite(score_fn(action), "acquisition score"), action) for action in available]
    # Stable tie-breaking makes replay deterministic and independent of input order.
    score, selected = min(
        scored,
        key=lambda pair: ((-pair[0] if maximize else pair[0]), pair[1].action_id),
    )
    return selected, score


def decide(
    method: Method,
    candidates: Sequence[StanceCandidate],
    evaluations: Sequence[CandidateEvaluation] = (),
    *,
    robust_threshold: float = 0.90,
    delta: Optional[float] = None,
    actions: Sequence[ObservationAction] = (),
    acquisition_score_fn: Optional[ScoreFunction] = None,
    objective_id: str = "",
    remaining_views: int = 0,
    remaining_time_s: float = 0.0,
    remaining_travel_m: float = 0.0,
) -> Decision:
    """Choose a stance or one acquisition action using fixed supplied inputs.

    The function never executes a trajectory. B3's callback must encode the
    frozen uncertainty-driven score (higher is better); B4's callback must
    encode expected terminal decision cost (lower is better). Every callback
    result and its objective identifier is returned for trial logging.
    """
    if method not in ("B0", "B1", "B2", "B3", "B4"):
        raise ValueError(f"unsupported method {method!r}")
    if not 0.0 < robust_threshold <= 1.0:
        raise ValueError("robust_threshold must be in (0, 1]")
    if method == "B0":
        if not candidates:
            raise ValueError("candidate set must be non-empty and fixed before evaluation")
        candidate_map = {item.candidate_id: item for item in candidates}
        if len(candidate_map) != len(candidates):
            raise ValueError("candidate_id values must be unique")
        evaluation_map: dict[str, CandidateEvaluation] = {}
    else:
        candidate_map, evaluation_map = _candidate_maps(candidates, evaluations)
    safe = {
        key: item for key, item in candidate_map.items()
        if item.reachable and item.collision_free
    }
    if not safe:
        return Decision(method, "stop", "no reachable collision-free stance candidate")

    if method == "B0":
        eligible = [item for item in safe.values() if item.inside_geometric_region]
        if not eligible:
            return Decision(method, "stop", "no candidate lies in geometric standing region")
        chosen = min(eligible, key=lambda item: (item.distance_from_start_m, item.candidate_id))
        return Decision(method, "execute", "nearest candidate in geometric region", chosen.candidate_id)

    if method == "B1":
        eligible = [
            (candidate_map[key], evaluation_map[key]) for key in safe
            if evaluation_map[key].nominal_bimanual_feasible
        ]
        if not eligible:
            return Decision(method, "stop", "no nominal simultaneous bimanual solution")
        candidate, evaluation = max(
            eligible,
            key=lambda pair: (_finite(pair[1].nominal_score, "nominal_score"),
                              -pair[0].distance_from_start_m, pair[0].candidate_id),
        )
        return Decision(method, "execute", "nominal simultaneous bimanual feasibility passed",
                         candidate.candidate_id, nominal_score=float(evaluation.nominal_score))

    if delta is None:
        raise ValueError("robust methods require a preallocated delta")
    sample_counts = {len(item.sample_bimanual_feasible) for item in evaluations}
    if len(sample_counts) != 1 or 0 in sample_counts:
        raise ValueError("all candidates require the same non-zero fixed validation sample count")
    robust = []
    for key in safe:
        evaluation = evaluation_map[key]
        empirical = sum(evaluation.sample_bimanual_feasible) / len(evaluation.sample_bimanual_feasible)
        lower = hoeffding_lower_bound(
            evaluation.sample_bimanual_feasible,
            candidate_count=len(candidates),
            delta=delta,
        )
        robust.append((lower, empirical, candidate_map[key], evaluation))
    lower, empirical, candidate, evaluation = max(
        robust, key=lambda item: (item[0], item[1], -item[2].distance_from_start_m,
                                 item[2].candidate_id)
    )
    if lower >= robust_threshold:
        return Decision(method, "execute", "robust feasibility lower bound passed",
                         candidate.candidate_id, nominal_score=evaluation.nominal_score,
                         empirical_feasibility=empirical, robust_lower_bound=lower)
    if method == "B2":
        return Decision(method, "stop", "robust feasibility lower bound below threshold",
                         candidate.candidate_id, nominal_score=evaluation.nominal_score,
                         empirical_feasibility=empirical, robust_lower_bound=lower)
    if acquisition_score_fn is None:
        raise ValueError(f"{method} requires its frozen acquisition_score_fn")
    selected, score = _best_action(
        actions, acquisition_score_fn,
        maximize=(method == "B3"), objective_id=objective_id,
        remaining_views=remaining_views, remaining_time_s=remaining_time_s,
        remaining_travel_m=remaining_travel_m,
    )
    if selected is None:
        return Decision(method, "stop", "robust readiness failed and acquisition budget is exhausted",
                         candidate.candidate_id, nominal_score=evaluation.nominal_score,
                         empirical_feasibility=empirical, robust_lower_bound=lower,
                         objective_id=objective_id or None)
    return Decision(method, "acquire", "robust readiness failed; selected budget-feasible observation",
                     candidate_id=candidate.candidate_id, action_id=selected.action_id,
                     nominal_score=evaluation.nominal_score, empirical_feasibility=empirical,
                     robust_lower_bound=lower, acquisition_score=score,
                     objective_id=objective_id)
