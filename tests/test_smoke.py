"""Smoke test: checks the package installs and imports. Real tests come with each module."""

import illiquid
from illiquid.cli import main


def test_package_has_version():
    assert illiquid.__version__ == "0.1.0"


def test_cli_runs(capsys):
    main([])
    assert "illiquid run" in capsys.readouterr().out


def test_check_command_reads_sample_data(capsys):
    main(["check", "data/sample"])
    out = capsys.readouterr().out
    assert "400 bonds" in out and "No problems" in out


def _threads_used(env_value):
    """Start a fresh Python, import our package and the model library, report the thread limit."""
    import os
    import subprocess
    import sys

    env = {k: v for k, v in os.environ.items() if k != "OMP_NUM_THREADS"}
    if env_value is not None:
        env["OMP_NUM_THREADS"] = env_value
    code = ("import illiquid, sklearn.ensemble, threadpoolctl; "
            "print(max(p['num_threads'] for p in threadpoolctl.threadpool_info() if p['user_api'] == 'openmp'))")
    return int(subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True).stdout)


def test_model_training_uses_two_threads_by_default():
    # One thread per core made runs ~2x slower on a busy machine (threads waiting on each other).
    assert _threads_used(None) == 2


def test_a_thread_count_set_by_the_user_still_wins():
    assert _threads_used("1") == 1
