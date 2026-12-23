"""Tests for error handling and CLI flag mapping in calibrate_masters."""

import logging
import sys
import threading
from unittest.mock import MagicMock, patch

import pytest

from ap_create_master.calibrate_masters import (
    generate_masters,
    main,
    monitor_pixinsight_progress_two_phase,
    run_pixinsight,
    write_master_imagetyp_headers,
)
from ap_create_master.master_matching import find_matching_master_for_flat

MODULE = "ap_create_master.calibrate_masters"


def run_main(argv):
    with patch.object(sys, "argv", ["ap-create-master", *argv]):
        return main()


def test_dryrun_does_not_create_directories(tmp_path):
    output = tmp_path / "output"
    with patch("ap_common.get_filtered_metadata", return_value={}):
        generate_masters(str(tmp_path), str(output), dryrun=True)
    assert not output.exists()


def test_progress_not_padded_when_stopped_early(tmp_path, caplog):
    stop = threading.Event()
    stop.set()
    missing = [tmp_path / "a.xisf", tmp_path / "b.xisf"]
    with patch(f"{MODULE}.ProgressTracker") as tracker:
        with caplog.at_level(logging.WARNING):
            monitor_pixinsight_progress_two_phase([], missing, stop, quiet=True)
    tracker.return_value.update.assert_not_called()
    assert "2 of 2 expected file(s) not found" in caplog.text


def test_progress_counts_existing_files(tmp_path):
    stop = threading.Event()
    stop.set()
    present = tmp_path / "a.xisf"
    present.write_text("x")
    with patch(f"{MODULE}.ProgressTracker") as tracker:
        monitor_pixinsight_progress_two_phase([], [present], stop, quiet=True)
    assert tracker.return_value.update.call_count == 1


def test_imagetyp_returns_updated_count_and_logs_traceback(tmp_path, caplog):
    good = tmp_path / "good.xisf"
    bad = tmp_path / "bad.xisf"
    good.write_text("x")
    bad.write_text("x")

    def update(path, *args, **kwargs):
        if path.endswith("bad.xisf"):
            raise OSError("disk full")

    with patch(f"{MODULE}.update_xisf_headers", side_effect=update):
        with caplog.at_level(logging.WARNING):
            count = write_master_imagetyp_headers(
                [(str(good), "bias"), (str(bad), "dark")]
            )
    assert count == 1
    assert any(r.exc_info for r in caplog.records)


def test_run_pixinsight_failure_logs_output_and_console_log(tmp_path, caplog):
    script = tmp_path / "20260101_000000_calibrate_masters.js"
    script.write_text("//")
    binary = tmp_path / "PixInsight.exe"
    binary.write_text("x")
    result = MagicMock(returncode=2, stdout="boom line")
    with patch("subprocess.run", return_value=result):
        with caplog.at_level(logging.WARNING):
            code = run_pixinsight(str(binary), str(script), [], [])
    assert code == 2
    assert "boom line" in caplog.text
    assert "20260101_000000.log" in caplog.text


def test_master_scan_failure_is_warning(tmp_path, caplog):
    with patch("ap_common.get_filtered_metadata", side_effect=OSError("denied")):
        with caplog.at_level(logging.WARNING):
            assert find_matching_master_for_flat(str(tmp_path), {}, "bias") is None
    assert any(
        r.levelno == logging.WARNING and "denied" in r.message for r in caplog.records
    )


@pytest.fixture
def pixinsight_run(tmp_path):
    """main() with PixInsight mocked; yields (run_pixinsight mock, master path)."""
    master = tmp_path / "masterBias.xisf"
    with (
        patch(
            f"{MODULE}.generate_masters",
            return_value=([str(tmp_path / "s.js")], [(str(master), "bias")]),
        ),
        patch(
            f"{MODULE}._discover_files",
            return_value={"bias": [], "dark": [], "flat": []},
        ),
        patch(f"{MODULE}.run_pixinsight", return_value=0) as run,
    ):
        yield run, master


def test_main_maps_flags_to_run_pixinsight(pixinsight_run):
    run, _ = pixinsight_run
    run_main(
        ["/in", "/out", "--pixinsight-binary", "/pi", "--instance-id", "7"]
        + ["--no-force-exit", "--quiet", "--debug"]
    )
    kwargs = run.call_args.kwargs
    assert run.call_args.args[0] == "/pi"
    assert kwargs == {
        "instance_id": 7,
        "force_exit": False,
        "quiet": True,
        "debug": True,
    }


def test_main_defaults(pixinsight_run):
    run, master = pixinsight_run
    master.write_text("x")
    with patch(f"{MODULE}.write_master_imagetyp_headers", return_value=1):
        code = run_main(["/in", "/out", "--pixinsight-binary", "/pi"])
    assert code == 0
    assert run.call_args.kwargs == {
        "instance_id": 123,
        "force_exit": True,
        "quiet": False,
        "debug": False,
    }


def test_main_fails_when_expected_master_missing(pixinsight_run, caplog):
    with caplog.at_level(logging.ERROR):
        code = run_main(["/in", "/out", "--pixinsight-binary", "/pi", "-q"])
    assert code == 1
    assert "masterBias.xisf" in caplog.text


def test_main_writes_headers_for_existing_masters_when_one_missing(tmp_path):
    good, bad = tmp_path / "good.xisf", tmp_path / "bad.xisf"
    good.write_text("x")
    files = [(str(good), "bias"), (str(bad), "dark")]
    with (
        patch(f"{MODULE}.generate_masters", return_value=(["s.js"], files)),
        patch(
            f"{MODULE}._discover_files",
            return_value={"bias": [], "dark": [], "flat": []},
        ),
        patch(f"{MODULE}.run_pixinsight", return_value=0),
        patch(f"{MODULE}.write_master_imagetyp_headers", return_value=1) as write,
    ):
        code = run_main(["/in", "/out", "--pixinsight-binary", "/pi", "-q"])
    assert code == 1
    write.assert_called_once_with(files)


def test_main_invalid_arguments_exit():
    with pytest.raises(SystemExit):
        run_main(["/in", "/out", "--instance-id", "abc"])
    with pytest.raises(SystemExit):
        run_main(["/in"])


def test_main_returns_pixinsight_exit_code(pixinsight_run):
    run, _ = pixinsight_run
    run.return_value = 3
    assert run_main(["/in", "/out", "--pixinsight-binary", "/pi"]) == 3
