import os
import re
from types import SimpleNamespace

import openpyxl
import pytest

import main
import ssh
import templates
from fakes import fake_prompt, fake_switch_reply


def _raise_switch_error(cmd):
    raise RuntimeError("switch went away")


def _fake_recording_connection(send_command, calls):
    # Like fakes.fake_connection, but records disconnect() calls in `calls`.
    def disconnect():
        calls.append("disconnect")

    return SimpleNamespace(send_command=send_command,
                           find_prompt=fake_prompt,
                           disconnect=disconnect)


def _fake_create_connection(connection):
    def create_connection(device):
        return connection

    return create_connection


def _skip_switch(template_key, run, workbook):
    return []


def _fake_recording_reply(sent):
    # Like fakes.fake_switch_reply, but records every command in `sent`.
    def send_command(cmd):
        sent.append(cmd)
        return fake_switch_reply(cmd)

    return send_command


def _clear_commands(sent):
    clears = []
    for i in range(len(sent)):
        if sent[i].startswith("clear "):
            clears.append(sent[i])
    return clears


# ---------- _parse_args ----------

def test_parse_args_returns_the_key_and_the_run(monkeypatch):
    monkeypatch.setattr("sys.argv", ["main.py", "200G", "initial"])
    assert main._parse_args() == ("200G", "initial")


def test_parse_args_accepts_initial_and_final_where_a_step_clears(monkeypatch):
    for key in ("200G", "400G", "800G"):
        for run in ("initial", "final"):
            monkeypatch.setattr("sys.argv", ["main.py", key, run])
            assert main._parse_args() == (key, run)


def test_parse_args_accepts_overnight_on_800g(monkeypatch):
    monkeypatch.setattr("sys.argv", ["main.py", "800G", "overnight"])
    assert main._parse_args() == ("800G", "overnight")
    monkeypatch.setattr("sys.argv", ["main.py", "800G-SONIC", "overnight"])
    assert main._parse_args() == ("800G-SONIC", "overnight")


def test_parse_args_refuses_overnight_where_it_has_no_rule(monkeypatch):
    for key in ("200G", "400G"):
        monkeypatch.setattr("sys.argv", ["main.py", key, "overnight"])
        with pytest.raises(SystemExit, match="usage"):
            main._parse_args()


def test_parse_args_refuses_a_key_without_its_run(monkeypatch):
    # No default, so a forgotten word can't clear the counters in the middle of a test.
    for key in ("200G", "400G", "800G"):
        monkeypatch.setattr("sys.argv", ["main.py", key])
        with pytest.raises(SystemExit, match="usage"):
            main._parse_args()


def test_parse_args_takes_sonic_without_a_run(monkeypatch):
    # SONiC never clears, so initial and final would send the same commands.
    monkeypatch.setattr("sys.argv", ["main.py", "800G-SONIC"])
    assert main._parse_args() == ("800G-SONIC", None)


def test_parse_args_refuses_initial_and_final_on_sonic(monkeypatch):
    for run in ("initial", "final"):
        monkeypatch.setattr("sys.argv", ["main.py", "800G-SONIC", run])
        with pytest.raises(SystemExit, match="usage"):
            main._parse_args()


def test_parse_args_refuses_an_unknown_run(monkeypatch):
    monkeypatch.setattr("sys.argv", ["main.py", "800G", "nightly"])
    with pytest.raises(SystemExit, match="usage"):
        main._parse_args()


def test_usage_lists_every_template_key_and_the_overnight_ones(monkeypatch):
    monkeypatch.setattr("sys.argv", ["main.py"])
    usage = (r"200G\|400G\|800G initial\|final, 800G-SONIC, "
             r"or 800G\|800G-SONIC overnight")
    with pytest.raises(SystemExit, match=usage):
        main._parse_args()


def test_parse_args_unknown_key_prints_usage(monkeypatch):
    monkeypatch.setattr("sys.argv", ["main.py", "300G", "initial"])
    with pytest.raises(SystemExit, match="usage"):
        main._parse_args()


def test_parse_args_missing_key_prints_usage(monkeypatch):
    monkeypatch.setattr("sys.argv", ["main.py"])
    with pytest.raises(SystemExit, match="usage"):
        main._parse_args()


# ---------- _steps_to_run ----------

def test_steps_to_run_keeps_every_step_on_an_initial_run():
    for key in templates.STEPS:
        assert main._steps_to_run(key, "initial") == templates.STEPS[key]


def test_steps_to_run_skips_the_clear_on_a_final_or_overnight_run():
    for key in ("200G", "400G", "800G"):
        for run in ("final", "overnight"):
            steps = main._steps_to_run(key, run)
            assert len(steps) == len(templates.STEPS[key]) - 1
            for i in range(len(steps)):
                assert steps[i].clears is False


def test_steps_to_run_keeps_every_sonic_step_on_every_run():
    # SONiC has no clear step. Its first step saves the tables the others read.
    for run in (None, "overnight"):
        assert main._steps_to_run("800G-SONIC", run) == templates.STEPS["800G-SONIC"]


# ---------- _run_on_switch ----------

def test_run_on_switch_clears_counters_on_an_initial_run(monkeypatch):
    sent = []
    connection = _fake_recording_connection(_fake_recording_reply(sent), [])
    monkeypatch.setattr(ssh, "create_connection", _fake_create_connection(connection))
    workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES["400G"])
    main._run_on_switch("400G", "initial", workbook)
    assert len(_clear_commands(sent)) == 32


def test_run_on_switch_never_clears_counters_on_a_final_run(monkeypatch):
    # The final run collects the BER and FEC bins counted since the initial run cleared them.
    sent = []
    connection = _fake_recording_connection(_fake_recording_reply(sent), [])
    monkeypatch.setattr(ssh, "create_connection", _fake_create_connection(connection))
    workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES["400G"])
    main._run_on_switch("400G", "final", workbook)
    assert _clear_commands(sent) == []
    assert len(sent) > 0


def test_run_on_switch_closes_connection_after_success(monkeypatch):
    calls = []
    connection = _fake_recording_connection(fake_switch_reply, calls)
    monkeypatch.setattr(ssh, "create_connection", _fake_create_connection(connection))
    workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES["200G"])
    main._run_on_switch("200G", "initial", workbook)
    assert calls == ["disconnect"]


def test_run_on_switch_closes_connection_when_a_step_fails(monkeypatch):
    calls = []
    connection = _fake_recording_connection(_raise_switch_error, calls)
    monkeypatch.setattr(ssh, "create_connection", _fake_create_connection(connection))
    workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES["200G"])
    with pytest.raises(RuntimeError, match="switch went away"):
        main._run_on_switch("200G", "initial", workbook)
    assert calls == ["disconnect"]


# ---------- _save_copy ----------

def test_save_copy_writes_key_run_and_timestamp_name_in_results_folder(monkeypatch, tmp_path):
    results = tmp_path / "RMA results"
    monkeypatch.setattr(main, "RESULTS_FOLDER", results)
    result_file = main._save_copy("200G", "initial", openpyxl.Workbook())
    saved = []
    for path in results.glob("*.xlsx"):
        saved.append(path)
    assert saved == [result_file]
    assert re.fullmatch(r"200G-initial_\d{8}_\d{6}\.xlsx", result_file.name)


def test_save_copy_names_a_final_and_an_overnight_run(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "RESULTS_FOLDER", tmp_path)
    result_file = main._save_copy("400G", "final", openpyxl.Workbook())
    assert re.fullmatch(r"400G-final_\d{8}_\d{6}\.xlsx", result_file.name)
    result_file = main._save_copy("800G", "overnight", openpyxl.Workbook())
    assert re.fullmatch(r"800G-overnight_\d{8}_\d{6}\.xlsx", result_file.name)


def test_save_copy_names_a_sonic_run_by_its_key_alone(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "RESULTS_FOLDER", tmp_path)
    result_file = main._save_copy("800G-SONIC", None, openpyxl.Workbook())
    assert re.fullmatch(r"800G-SONIC_\d{8}_\d{6}\.xlsx", result_file.name)


# ---------- main ----------

def test_main_opens_the_saved_copy(monkeypatch, tmp_path):
    opened = []
    monkeypatch.setattr("sys.argv", ["main.py", "200G", "initial"])
    monkeypatch.setattr(main, "_run_on_switch", _skip_switch)
    monkeypatch.setattr(main, "RESULTS_FOLDER", tmp_path)
    monkeypatch.setattr(os, "startfile", opened.append)   # Don't open Excel during tests.
    main.main()
    assert len(opened) == 1
    assert opened[0].parent == tmp_path
