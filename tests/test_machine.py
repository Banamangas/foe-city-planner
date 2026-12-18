from foeopt.machine import pick_parallelism

def test_strong_cpu_keeps_today_setting():
    p = pick_parallelism(16)
    assert (p["workers"], p["probe_workers"], p["reduced"], p["warn"]) == (6, 2, False, False)

def test_eight_threads_leaves_headroom():
    assert (pick_parallelism(8)["workers"], pick_parallelism(8)["probe_workers"]) == (3, 2)

def test_four_threads():
    p = pick_parallelism(4)
    assert (p["workers"], p["probe_workers"], p["reduced"], p["warn"]) == (1, 2, True, False)

def test_tiny_or_unknown_machine_still_runs_and_warns():
    for n in (None, 1, 2):
        p = pick_parallelism(n)
        assert p["workers"] >= 1 and p["probe_workers"] >= 1 and p["warn"]

def test_low_memory_warns():
    assert pick_parallelism(16, mem_gb=3.0)["warn"]

def test_never_above_twelve_threads():
    assert pick_parallelism(64)["threads"] == 12


def test_all_cores_on_four_threads_is_four_by_one():
    p = pick_parallelism(4, all_cores=True)
    assert (p["workers"], p["probe_workers"], p["threads"]) == (4, 1, 4)


def test_all_cores_on_two_threads():
    p = pick_parallelism(2, all_cores=True)
    assert (p["workers"], p["probe_workers"]) == (2, 1)


def test_all_cores_on_a_desktop_keeps_two_per_worker_and_the_cap():
    p = pick_parallelism(16, all_cores=True)
    assert (p["workers"], p["probe_workers"], p["threads"]) == (6, 2, 12)


def test_all_cores_threads_reports_what_the_switch_would_give():
    assert pick_parallelism(4)["all_cores_threads"] == 4
    assert pick_parallelism(4)["threads"] == 2


def test_rebase_first_only_below_full_threads():
    assert pick_parallelism(4)["rebase_first"] == 20.0
    assert pick_parallelism(16)["rebase_first"] == 0.0


def test_all_cores_keeps_the_first_polish_at_full_threads():
    assert pick_parallelism(16, all_cores=True)["rebase_first"] == 20.0
    assert pick_parallelism(16)["rebase_first"] == 0.0   # desktop default unchanged
    assert pick_parallelism(4)["rebase_first"] == 20.0
