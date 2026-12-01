from __future__ import annotations

import os
import threading
import time
from math import prod

import streamlit as st

from thesis_allocation.app import demo
from thesis_allocation.app import session as sess
from thesis_allocation.app.grid_examples import find_example, is_example_id
from thesis_allocation.app.grid_job import GridJob
from thesis_allocation.app.grid_results_view import render_results
from thesis_allocation.app.main import fmt_duration, require_inputs
from thesis_allocation.engine.config import AllocationConfig
from thesis_allocation.engine.grid_search import (
    GRANULARITY_PRESETS,
    GridRunResult,
    GridSearchReport,
    count_combos,
    run_grid_search,
)
from thesis_allocation.engine.solver import solve_allocation

state = sess.get_state()

_CONFIRM_THRESHOLD = 400

_RETENTION = 10

AXES: tuple[str, ...] = ("rank1", "rank2", "rank3", "rank4", "rank5", "unranked")
PRESET_LEVELS: dict[str, int] = {"Coarse": 1, "Fine": 2, "Quick (all five rank axes)": 3}

st.title("🔎 Grid Search")
st.caption("Sweep preference cost vectors, compare first choices vs fairness, apply the winner.")
if demo.demo_mode():
    st.info(demo.grid_search_note(os.cpu_count() or 1))

require_inputs(state, message="Upload (and validate) the survey and topics master first.")
td = state.topics_data
assert td is not None


def _current_report() -> GridSearchReport | None:
    report_id = sess.grid_report_id()
    return sess.grid_cache().get(report_id) if report_id else None


def _current_costs() -> dict[str, int]:
    values = {
        f"rank{i}": int(cost) for i, cost in enumerate(state.config.costs.rank_costs, start=1)
    }
    values["unranked"] = int(state.config.costs.unranked_cost)
    return values


def _build_levels(
    selected: list[str], ladder: dict[str, tuple[int, ...]]
) -> dict[str, tuple[int, ...]]:
    current = _current_costs()
    return {axis: ladder[axis] if axis in selected else (current[axis],) for axis in AXES}


def _store_report(report: GridSearchReport) -> None:
    report_id = sess.run_id()
    cache = sess.grid_cache()
    cache[report_id] = report
    while len(cache) > _RETENTION:
        cache.pop(next(iter(cache)))
    sess.set_grid_report_id(report_id)


def _sweep_worker(
    job: GridJob,
    students: list,
    topics: list,
    coaches: list,
    departments: list,
    base_config: AllocationConfig,
    levels: dict[str, tuple[int, ...]],
    workers: int,
) -> None:
    def _progress(index: int, total: int, result: GridRunResult) -> None:
        status = "error" if result.error is not None else result.status
        job.last_text = f"last combo {list(result.combo.rank_costs)}: {status}"
        job.done += 1

    try:
        job.report = run_grid_search(
            students,
            topics,
            coaches,
            departments,
            base_config,
            levels=levels,
            time_limit_sec=job.time_limit,
            progress=_progress,
            max_workers=workers,
            stop=job.stop.is_set,
        )
    except Exception as exc:
        job.error = str(exc)
    finally:
        job.finished = True


def _benchmark_worker(
    job: GridJob,
    students: list,
    topics: list,
    coaches: list,
    departments: list,
    base_config: AllocationConfig,
) -> None:
    try:
        cfg = AllocationConfig.from_dict(base_config.to_dict())
        cfg.solver.time_limit_sec = job.time_limit
        started = time.perf_counter()
        solve_allocation(students, topics, coaches, departments, cfg)
        job.bench_sec = time.perf_counter() - started
        job.done = 1
    except Exception as exc:
        job.error = str(exc)
    finally:
        job.finished = True


def _start_job(job: GridJob, target, args) -> None:
    active = sess.grid_job()
    if active is not None and not active.finished:
        sess.flash("A job is already running — wait or stop it first.", "warning")
        return
    sess.set_grid_job(job)
    threading.Thread(target=target, args=args, daemon=True).start()
    st.rerun()


def start_sweep(levels: dict[str, tuple[int, ...]], time_limit_sec: int, workers: int) -> None:
    job = GridJob("sweep", count_combos(levels), time_limit_sec)
    _start_job(
        job,
        _sweep_worker,
        (
            job,
            state.students,
            td.topics,
            td.coaches,
            td.departments,
            AllocationConfig.from_dict(state.config.to_dict()),
            levels,
            workers,
        ),
    )


def start_benchmark(time_limit_sec: int) -> None:
    job = GridJob("benchmark", 1, time_limit_sec)
    _start_job(
        job,
        _benchmark_worker,
        (
            job,
            state.students,
            td.topics,
            td.coaches,
            td.departments,
            AllocationConfig.from_dict(state.config.to_dict()),
        ),
    )


@st.fragment(run_every=0.5)
def _job_monitor() -> None:
    job = sess.grid_job()
    if job is None:
        return
    if not job.finished:
        label = "Benchmarking one solve…" if job.kind == "benchmark" else "Sweeping the grid…"
        frac = min(job.done / job.total, 1.0) if job.total else 0.0
        detail = f" — {job.last_text}" if job.last_text else ""
        st.progress(frac, text=f"{label} {job.done}/{job.total}{detail}")
        if job.kind == "sweep":
            if job.stop.is_set():
                st.info("Stopping — waiting for running solves to finish…")
            elif st.button(
                "⏹️ Stop",
                key="ta_grid_stop",
                help="Skips the remaining combos; every solve that already finished is kept.",
            ):
                job.stop.set()
        else:
            st.caption(
                f"One solve at the {job.time_limit}s limit — not "
                "stoppable, done within that time at most."
            )
        return
    if job.error is not None:
        sess.flash(f"{job.kind} failed: {job.error}", "error")
    elif job.kind == "sweep":
        report = job.report
        if report is None:
            sess.flash(f"{job.kind} finished without a report — please retry.", "error")
        elif report.results:
            if report.stopped:
                sess.flash(
                    f"Sweep stopped — keeping the {len(report.results)} "
                    f"of {job.total} combos that finished.",
                    "warning",
                )
            _store_report(report)
        elif report.stopped:
            sess.flash("Sweep stopped before any combo finished.", "warning")
        else:
            sess.flash(
                "No admissible combos — every combination failed the monotonic "
                "rank-cost filter (rank1 ≤ … ≤ rank5) at the current held costs. "
                "Adjust the axes or the held values.",
                "warning",
            )
    elif job.bench_sec is not None:
        sess.set_grid_bench((job.bench_sec, job.time_limit))
        sess.flash(
            f"Benchmark: one solve took {job.bench_sec:.1f}s — the time estimate below is updated.",
            "info",
        )
    sess.set_grid_job(None)
    st.rerun(scope="app")


st.subheader("Sweep setup")

axes = st.multiselect(
    "Axes to sweep",
    list(AXES),
    default=["rank1", "rank3"],
    key="ta_grid_axes",
    help="Non-selected axes stay at the current configuration values from the Configure page.",
)
preset = st.selectbox(
    "Value ladder",
    list(PRESET_LEVELS),
    index=0,
    key="ta_grid_preset",
    help="Coarse: 5–7 values per axis. Fine: 10–11 values per axis (much bigger grids). "
    "Quick: 1–6 values per axis, 22 solves with all five rank axes selected — for "
    "small servers.",
)
time_limit = st.slider(
    "Time limit per solve (s)",
    min_value=5,
    max_value=120,
    value=30,
    step=5,
    key="ta_grid_timelimit",
)
cpu = os.cpu_count() or 1
workers = st.slider(
    "Cores (parallel solves)",
    min_value=1,
    max_value=cpu,
    value=min(8, cpu),
    step=1,
    key="ta_grid_workers",
    help="Each combo runs its own CBC solver process; this many solve at once.",
)

ladder = GRANULARITY_PRESETS[PRESET_LEVELS[preset]]
raw_combos = prod(len(ladder[axis]) for axis in axes)
n_admissible = count_combos(_build_levels(axes, ladder))
current = _current_costs()
held = [axis for axis in AXES if axis not in axes]
active_job = sess.grid_job()
job_running = active_job is not None and not active_job.finished

st.caption(
    f"Raw grid: **{raw_combos}** {'solve' if raw_combos == 1 else 'solves'} before the "
    f"monotonic rank-cost filter ({n_admissible} after), {time_limit}s limit each."
)
if held:
    st.caption(
        "Held at the current config: " + " · ".join(f"{axis} {current[axis]}" for axis in held)
    )

per_solve: float | None = None
source = ""
bench = sess.grid_bench()
if bench is not None:
    per_solve, bench_limit = bench
    source = f"benchmark: {per_solve:.1f}s per solve"
    if bench_limit != time_limit:
        source += f" at the {bench_limit}s limit — rerun to refresh"
else:
    prior = _current_report()
    if prior is not None and prior.results and not is_example_id(sess.grid_report_id()):
        per_solve = sum(result.solve_time_sec for result in prior.results) / len(prior.results)
        source = f"last sweep's average: {per_solve:.1f}s per solve"
if per_solve is not None:
    st.caption(
        f"Estimated sweep time: **{fmt_duration(per_solve * n_admissible / workers)}** "
        f"— {source} × {n_admissible} "
        f"{'solve' if n_admissible == 1 else 'solves'} ÷ {workers} cores."
    )
else:
    st.caption("No timing yet — benchmark one solve for a sweep-time estimate.")

if n_admissible < workers:
    idle = workers - n_admissible
    st.caption(
        f"⚠️ Only {n_admissible} admissible combos — {idle} of the {workers} "
        "selected cores would stay idle; a sweep cannot use more cores "
        "than it has combos."
    )

if st.button(
    "⏱ Benchmark one solve",
    key="ta_grid_benchmark",
    disabled=job_running,
    help="Times a single solve at the current costs and time limit, "
    "then extrapolates to the whole grid.",
):
    start_benchmark(time_limit)

confirmed = False
if raw_combos > _CONFIRM_THRESHOLD:
    st.warning(
        f"This will run {raw_combos} solves — at {time_limit}s per solve "
        "that can take a while. Confirm to enable the run button."
    )
    confirmed = st.checkbox("I want to run this large sweep", key="ta_grid_confirm")

if st.button(
    "▶️ Run grid search",
    type="primary",
    key="ta_grid_run",
    disabled=job_running or (raw_combos > _CONFIRM_THRESHOLD and not confirmed),
):
    start_sweep(_build_levels(axes, ladder), time_limit, workers)

_job_monitor()


report = _current_report()
example = find_example(state, sess.samples_dir())
if report is None:
    st.info("No sweep yet — pick the axes and press **Run grid search**.")
    if example is not None:
        example_id, bundled = example
        st.caption(
            "A precomputed sweep of exactly these inputs and settings ships with the "
            "sample data: all five rank axes on the Coarse ladder."
        )
        if st.button(
            f"📦 Show the example sweep ({bundled.label})",
            key="ta_grid_example",
            disabled=job_running,
        ):
            sess.grid_cache()[example_id] = bundled.report
            sess.set_grid_report_id(example_id)
            st.rerun()
else:
    notice = None
    if is_example_id(sess.grid_report_id()):
        label = example[1].label if example is not None else "computed beforehand"
        notice = (
            f"📦 Precomputed example sweep ({label}), loaded from the sample data — "
            "not computed on this server. Run your own sweep above to replace it."
        )
    render_results(report, state, _RETENTION, notice=notice)
