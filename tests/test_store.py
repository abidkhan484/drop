from concurrent.futures import ThreadPoolExecutor

import pytest

from dropship import store
from dropship.store import NoRun, Run


@pytest.fixture(autouse=True)
def own_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "RUNS", tmp_path / "runs")


def test_a_start_that_failed_does_not_hide_the_last_good_run():
    with pytest.raises(NoRun):
        Run.latest()
    good = Run.create({})
    good.write("lists/kitchen", [])
    Run.create({}).log("Daraz Bangladesh", "Stopped", "refused the visit")  # it ended before any list was written
    assert Run.latest().id == good.id


def test_a_file_that_is_still_being_written_is_not_read():
    run = Run.create({})
    run.write("picks/kitchen", {"kept": []})
    (run.path / "picks" / ".home-x1y2.json").write_text('{"kept": [')
    assert run.all("picks") == {"kitchen": {"kept": []}}


def test_starts_in_the_same_second_get_a_folder_each():
    with ThreadPoolExecutor(8) as pool:
        assert len({run.id for run in pool.map(Run.create, [{}] * 8)}) == 8
