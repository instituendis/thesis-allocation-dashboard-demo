from __future__ import annotations

from thesis_allocation.engine.config import (
    AllocationConfig,
)
from thesis_allocation.engine.solver import (
    solve_allocation,
)


def test_a_time_limit_incumbent_is_not_optimal() -> None:
    import pulp

    from thesis_allocation.engine.solver import _cbc_status

    model = pulp.LpProblem("stopped", pulp.LpMinimize)
    model.sol_status = pulp.LpSolutionIntegerFeasible
    assert _cbc_status(model, pulp.LpStatusOptimal) == "time_limit"
    model.sol_status = pulp.LpSolutionNoSolutionFound
    assert _cbc_status(model, pulp.LpStatusNotSolved) == "time_limit"
    model.sol_status = pulp.LpSolutionOptimal
    assert _cbc_status(model, pulp.LpStatusOptimal) == "optimal"
    assert _cbc_status(model, pulp.LpStatusInfeasible) == "infeasible"


def test_an_infeasible_verdict_after_the_time_limit_is_unproven() -> None:
    import pulp

    from thesis_allocation.engine.solver import _cbc_status

    model = pulp.LpProblem("stopped", pulp.LpMinimize)
    model.sol_status = pulp.LpSolutionNoSolutionFound
    assert _cbc_status(model, pulp.LpStatusInfeasible, hit_limit=True) == "time_limit"
    assert _cbc_status(model, pulp.LpStatusInfeasible, hit_limit=False) == "infeasible"
    model.sol_status = pulp.LpSolutionInfeasible
    assert _cbc_status(model, pulp.LpStatusInfeasible, hit_limit=True) == "infeasible"


def test_a_tiny_time_limit_on_the_demo_sample_is_never_called_infeasible() -> None:
    from pathlib import Path

    from thesis_allocation.io.pipeline import EntityPrecedence, load_inputs

    demo = Path(__file__).resolve().parents[1] / "samples" / "demo"
    survey = demo / "survey-synthetic.csv"
    topics = demo / "topics-master.csv"
    loaded = load_inputs(
        (survey.name, survey.read_bytes()),
        None,
        (topics.name, topics.read_bytes()),
        None,
        entity_precedence=EntityPrecedence.FLAG_WINS,
    )
    assert loaded.topics_data is not None
    cfg = AllocationConfig.default()
    cfg.solver.time_limit_sec = 0.015
    data = loaded.topics_data
    for _ in range(5):
        result = solve_allocation(loaded.students, data.topics, data.coaches, data.departments, cfg)
        assert result.status in ("optimal", "time_limit")


def _integer_infeasible_world(factories):
    students = [
        factories.make_student("s1", ("t1", "t2")),
        factories.make_student("s2", ("t3", "t4")),
    ]
    topics = [
        factories.make_topic("t1", "cY", "D", capacity=5),
        factories.make_topic("t2", "cC", "E", capacity=5),
        factories.make_topic("t3", "cC", "D", capacity=5),
        factories.make_topic("t4", "cY", "E", capacity=5),
    ]
    coaches = [
        factories.make_coach("cC", capacity=1, min_capacity=1),
        factories.make_coach("cY", capacity=10),
    ]
    departments = [
        factories.make_department("D", desired_min=1, desired_max=1),
        factories.make_department("E"),
    ]
    cfg = AllocationConfig.from_dict(
        {
            "capacity": {
                "coach_min_mode": "hard",
                "dept_min_mode": "hard",
                "dept_max_mode": "hard",
            },
            "costs": {"allow_unranked": False},
        }
    )
    return students, topics, coaches, departments, cfg


def test_cbc_reports_its_own_time_and_the_log_file_is_removed(factories, monkeypatch) -> None:
    from pathlib import Path

    from thesis_allocation.engine import solver as engine_solver

    seen: list[tuple[str, float | None]] = []
    real = engine_solver._cbc_seconds

    def spy(log_path: str) -> float | None:
        seen.append((log_path, real(log_path)))
        return seen[-1][1]

    monkeypatch.setattr(engine_solver, "_cbc_seconds", spy)
    students, topics, coaches, departments, cfg = _integer_infeasible_world(factories)
    result = solve_allocation(students, topics, coaches, departments, cfg)

    assert result.status == "infeasible"
    assert len(seen) == 1
    log_path, cbc_seconds = seen[0]
    assert cbc_seconds is not None and 0.0 <= cbc_seconds < 5.0
    assert not Path(log_path).exists()


def test_cbc_seconds_reads_the_closing_line_of_the_log(tmp_path) -> None:
    from thesis_allocation.engine.solver import _cbc_seconds

    log = tmp_path / "cbc.log"
    log.write_text(
        "Result - Stopped on time limit\n"
        "Time (Wallclock seconds):       0.07\n"
        "Total time (CPU seconds):       1.17   (Wallclock seconds):       1.29\n",
        encoding="utf-8",
    )
    assert _cbc_seconds(str(log)) == 1.29
    log.write_text("Total time (CPU seconds): 2.50 (Wallclock seconds): 2.41\n", encoding="utf-8")
    assert _cbc_seconds(str(log)) == 2.5
    log.write_text("Pre-processing says infeasible or unbounded\n", encoding="utf-8")
    assert _cbc_seconds(str(log)) is None
    assert _cbc_seconds(str(tmp_path / "missing.log")) is None


def test_the_time_limit_is_judged_on_cbcs_clock_not_on_file_io() -> None:
    from thesis_allocation.engine.solver import _used_time_limit

    assert _used_time_limit(4, elapsed=5.1, cbc_seconds=1.29) is False
    assert _used_time_limit(1, elapsed=5.1, cbc_seconds=1.29) is True
    assert _used_time_limit(0.015, elapsed=0.3, cbc_seconds=0.04) is True
    assert _used_time_limit(2, elapsed=5.1, cbc_seconds=None) is True
    assert _used_time_limit(2, elapsed=0.4, cbc_seconds=None) is False


def test_a_solve_counts_as_stopped_from_half_its_limit_on() -> None:
    from thesis_allocation.engine.solver import _used_time_limit

    assert _used_time_limit(1, elapsed=1.6, cbc_seconds=0.82) is True
    assert _used_time_limit(1, elapsed=1.6, cbc_seconds=0.5) is True
    assert _used_time_limit(1, elapsed=1.6, cbc_seconds=0.49) is False
    assert _used_time_limit(60, elapsed=70.0, cbc_seconds=1.29) is False
    assert _used_time_limit(1, elapsed=0.5, cbc_seconds=None) is True


def test_an_integer_infeasible_model_is_infeasible_only_inside_the_limit(
    factories, monkeypatch
) -> None:
    from thesis_allocation.engine import solver as engine_solver

    students, topics, coaches, departments, cfg = _integer_infeasible_world(factories)
    result = solve_allocation(students, topics, coaches, departments, cfg)
    assert result.status == "infeasible"
    assert result.assignments == [] and result.objective is None

    monkeypatch.setattr(engine_solver, "_used_time_limit", lambda *args, **kwargs: True)
    result = solve_allocation(students, topics, coaches, departments, cfg)
    assert result.status == "time_limit"
    assert result.assignments == [] and result.objective is None
    assert result.unassigned == [
        ("s1", engine_solver.NOT_ASSIGNED_REASON),
        ("s2", engine_solver.NOT_ASSIGNED_REASON),
    ]


def test_a_time_limit_stop_without_an_integer_solution_returns_no_allocation(
    factories, monkeypatch
) -> None:
    import pulp

    from thesis_allocation.engine import solver as engine_solver

    def relaxation_only(model: pulp.LpProblem, time_limit_sec: float) -> str:
        for var in model.variables():
            var.varValue = 0.6
        model.sol_status = pulp.LpSolutionNoSolutionFound
        return "time_limit"

    students = [factories.make_student(sid, preferences=("t1", "t2")) for sid in ("s1", "s2")]
    world = (
        students,
        [factories.make_topic("t1"), factories.make_topic("t2")],
        [factories.make_coach("c1", capacity=4)],
        [],
    )
    monkeypatch.setattr(engine_solver, "_cbc_solve", relaxation_only)
    result = solve_allocation(*world, AllocationConfig.default())
    assert result.status == "time_limit"
    assert result.assignments == []
    assert result.objective is None
    assert result.unassigned == [
        ("s1", engine_solver.NOT_ASSIGNED_REASON),
        ("s2", engine_solver.NOT_ASSIGNED_REASON),
    ]
    assert all(fill.assigned == 0 for fill in result.diagnostics.topics.values())


def test_a_time_limit_stop_with_an_integer_solution_keeps_it(factories, monkeypatch) -> None:
    import pulp

    from thesis_allocation.engine import solver as engine_solver

    real = engine_solver._cbc_solve

    def incumbent(model: pulp.LpProblem, time_limit_sec: float) -> str:
        real(model, time_limit_sec)
        model.sol_status = pulp.LpSolutionIntegerFeasible
        return "time_limit"

    students = [factories.make_student(sid, preferences=("t1", "t2")) for sid in ("s1", "s2")]
    world = (
        students,
        [factories.make_topic("t1"), factories.make_topic("t2")],
        [factories.make_coach("c1", capacity=4)],
        [],
    )
    monkeypatch.setattr(engine_solver, "_cbc_solve", incumbent)
    result = solve_allocation(*world, AllocationConfig.default())
    assert result.status == "time_limit"
    assert sorted(a.student_id for a in result.assignments) == ["s1", "s2"]
    assert result.objective is not None
    assert result.unassigned == []
