from thesis_allocation.engine.config import (
    AllocationConfig,
    CapacityConfig,
    CostConfig,
    SolverConfig,
)
from thesis_allocation.engine.entities import (
    Assignment,
    Coach,
    Department,
    Student,
    Topic,
)

__version__ = "0.0.8"

__all__ = [
    "AllocationConfig",
    "Assignment",
    "CapacityConfig",
    "Coach",
    "CostConfig",
    "Department",
    "SolverConfig",
    "Student",
    "Topic",
    "__version__",
]
