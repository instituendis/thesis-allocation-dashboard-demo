from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any

TIE_COST_POLICIES: tuple[str, ...] = ("best", "average", "worst")

TIER_RANK_MODES: tuple[str, ...] = ("competition", "dense")


@dataclass
class CostConfig:
    rank_costs: tuple[int, ...] = (0, 1, 100, 1500, 2500)
    unranked_cost: int = 5000
    allow_unranked: bool = True
    tie_cost: str = "best"
    tier_rank_mode: str = "competition"
    strict_preference_tiebreak: bool = False


MIN_MODES: tuple[str, ...] = ("soft", "hard")

MAX_MODES: tuple[str, ...] = ("soft", "hard")


@dataclass(frozen=True)
class RankLimits:
    min_rank: int | None = None
    max_rank: int | None = 5
    excluded: tuple[int, ...] = ()

    def admits(self, rank: int) -> bool:
        if self.min_rank is not None and rank < self.min_rank:
            return False
        if self.max_rank is not None and rank > self.max_rank:
            return False
        return rank not in self.excluded


@dataclass
class CapacityConfig:
    allow_topic_overflow: bool = False
    allow_coach_overflow: bool = False
    dept_min_mode: str = "soft"
    topic_min_mode: str = "soft"
    coach_min_mode: str = "soft"
    enforce_dept_max: bool = True
    dept_max_mode: str = "soft"
    dept_shortfall_penalty: int = 1000
    dept_overflow_penalty: int = 6000
    topic_overflow_penalty: int = 800
    coach_overflow_penalty: int = 600
    topic_shortfall_penalty: int = 900
    coach_shortfall_penalty: int = 800
    target_deviation_penalty: int = 20


@dataclass
class SolverConfig:
    time_limit_sec: int = 60
    epsilon_suboptimal: float | None = None
    balance_target: str = "topics"
    leximin_phase2: bool = False


BALANCE_TARGETS: tuple[str, ...] = ("topics", "coaches", "departments")


@dataclass
class AllocationConfig:
    costs: CostConfig = field(default_factory=CostConfig)
    capacity: CapacityConfig = field(default_factory=CapacityConfig)
    solver: SolverConfig = field(default_factory=SolverConfig)
    rank_limits: RankLimits = field(default_factory=RankLimits)

    @classmethod
    def default(cls) -> AllocationConfig:
        return cls(
            costs=CostConfig(),
            capacity=CapacityConfig(),
            solver=SolverConfig(),
            rank_limits=RankLimits(),
        )

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "costs": asdict(self.costs),
            "capacity": asdict(self.capacity),
            "solver": asdict(self.solver),
            "rank_limits": asdict(self.rank_limits),
        }
        data["costs"]["rank_costs"] = list(self.costs.rank_costs)
        data["rank_limits"]["excluded"] = list(self.rank_limits.excluded)
        return data

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> AllocationConfig:
        rank_limits_data = _known(d.get("rank_limits", {}), RankLimits)
        if "excluded" in rank_limits_data:
            rank_limits_data["excluded"] = tuple(rank_limits_data["excluded"])
        costs_data = _known(d.get("costs", {}), CostConfig)
        if "rank_costs" in costs_data:
            costs_data["rank_costs"] = tuple(costs_data["rank_costs"])
        cfg = cls(
            costs=CostConfig(**costs_data),
            capacity=CapacityConfig(**_known(d.get("capacity", {}), CapacityConfig)),
            solver=SolverConfig(**_known(d.get("solver", {}), SolverConfig)),
            rank_limits=RankLimits(**rank_limits_data),
        )
        errors = cfg.validate()
        if errors:
            raise ValueError("invalid config: " + "; ".join(errors))
        return cfg

    def save_json(self, path: str | Any) -> None:
        text = json.dumps(self.to_dict(), indent=2)
        if hasattr(path, "write"):
            path.write(text)
        else:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)

    @classmethod
    def load_json(cls, path: str | Any) -> AllocationConfig:
        if hasattr(path, "read"):
            data = json.loads(path.read().decode("utf-8"))
        else:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        return cls.from_dict(data)

    def validate(self) -> list[str]:
        errors: list[str] = []
        if not self.costs.rank_costs or any(c < 0 for c in self.costs.rank_costs):
            errors.append("costs.rank_costs must be a non-empty tuple of non-negative ints")
        if self.costs.tie_cost not in TIE_COST_POLICIES:
            errors.append("costs.tie_cost must be 'best', 'average' or 'worst'")
        if self.costs.tier_rank_mode not in TIER_RANK_MODES:
            errors.append("costs.tier_rank_mode must be 'competition' or 'dense'")
        if self.costs.unranked_cost < 0:
            errors.append("costs.unranked_cost must be non-negative")
        if self.capacity.dept_min_mode not in MIN_MODES:
            errors.append("capacity.dept_min_mode must be 'soft' or 'hard'")
        if self.capacity.topic_min_mode not in MIN_MODES:
            errors.append("capacity.topic_min_mode must be 'soft' or 'hard'")
        if self.capacity.coach_min_mode not in MIN_MODES:
            errors.append("capacity.coach_min_mode must be 'soft' or 'hard'")
        if self.capacity.dept_max_mode not in MAX_MODES:
            errors.append("capacity.dept_max_mode must be 'soft' or 'hard'")
        if self.capacity.dept_shortfall_penalty < 0:
            errors.append("capacity.dept_shortfall_penalty must be non-negative")
        if self.capacity.dept_overflow_penalty < 0:
            errors.append("capacity.dept_overflow_penalty must be non-negative")
        if self.capacity.topic_overflow_penalty < 0:
            errors.append("capacity.topic_overflow_penalty must be non-negative")
        if self.capacity.coach_overflow_penalty < 0:
            errors.append("capacity.coach_overflow_penalty must be non-negative")
        if self.capacity.topic_shortfall_penalty < 0:
            errors.append("capacity.topic_shortfall_penalty must be non-negative")
        if self.capacity.coach_shortfall_penalty < 0:
            errors.append("capacity.coach_shortfall_penalty must be non-negative")
        if self.capacity.target_deviation_penalty < 0:
            errors.append("capacity.target_deviation_penalty must be non-negative")
        limit = self.solver.time_limit_sec
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            errors.append("solver.time_limit_sec must be a whole number of seconds, at least 1")
        if self.solver.epsilon_suboptimal is not None and not (
            0 < self.solver.epsilon_suboptimal <= 0.5
        ):
            errors.append("solver.epsilon_suboptimal must be None or in (0, 0.5]")
        if self.solver.balance_target not in BALANCE_TARGETS:
            errors.append("solver.balance_target must be one of " + ", ".join(BALANCE_TARGETS))
        if self.solver.leximin_phase2 and self.solver.epsilon_suboptimal is not None:
            errors.append(
                "solver.leximin_phase2 and solver.epsilon_suboptimal are mutually exclusive "
                "second phases; enable at most one"
            )
        if self.rank_limits.min_rank is not None and not 1 <= self.rank_limits.min_rank <= 5:
            errors.append("rank_limits.min_rank must be None or in 1..5")
        if self.rank_limits.max_rank is not None and not 1 <= self.rank_limits.max_rank <= 5:
            errors.append("rank_limits.max_rank must be None or in 1..5")
        if (
            self.rank_limits.min_rank is not None
            and self.rank_limits.max_rank is not None
            and self.rank_limits.min_rank > self.rank_limits.max_rank
        ):
            errors.append("rank_limits.min_rank must not exceed rank_limits.max_rank")
        if any(rank < 1 or rank > 5 for rank in self.rank_limits.excluded):
            errors.append("rank_limits.excluded must contain only ranks in 1..5")
        return errors


def _known(d: dict[str, Any], dataclass_cls: type) -> dict[str, Any]:
    field_names = {f.name for f in dataclass_cls.__dataclass_fields__.values()}
    return {k: v for k, v in d.items() if k in field_names}
