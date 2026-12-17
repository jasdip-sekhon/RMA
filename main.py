import os
import sys
import time
from datetime import datetime
from pathlib import Path

import openpyxl

import checks
import excel
import ssh
import templates

SWITCHES = {
    "200G": {"device_type": "arista_eos", "host": "192.168.11.220", "username": "admin", "password": "pxq123"},
    "400G": {"device_type": "arista_eos", "host": "192.168.11.221", "username": "admin", "password": "pxq123"},
    "800G": {"device_type": "arista_eos", "host": "192.168.11.200", "username": "admin", "password": "pxq123"},
    "800G-SONIC": {"device_type": "linux", "host": "192.168.11.213", "username": "admin", "password": "password"},
}

RESULTS_FOLDER = Path.home() / "Documents" / "RMA results"


def _print_like_terminal(prompt, cmd, lines):
    print(prompt + cmd)
    for i in range(len(lines)):
        print(lines[i])


def _step_timing(tab, count, start):
    # "==" makes the step lines easy to find among the switch output.
    seconds = round(time.monotonic() - start)
    return "== " + tab + ": " + str(count) + " commands, " + str(seconds) + " s"


def _run_steps(connection, workbook, prompt, steps):
    port_outputs = []
    for i in range(len(steps)):
        step = steps[i]
        start = time.monotonic()
        cmds = excel.read_commands(workbook, step.tab, step.command_cells)

        blocks = []
        for j in range(len(cmds)):
            cmd = cmds[j]
            first_port = j == 0
            lines = ssh.run(connection, cmd)
            _print_like_terminal(prompt, cmd, lines)
            block = excel.format_output(prompt, cmd, lines, step.layout, first_port,
                                        step.lines_per_port)
            blocks.append(block)
            if step.check is not None:
                port_outputs.append(checks.PortOutput(step.check, j + 1, lines,
                                                      step.lines_per_port))
        print(_step_timing(step.tab, len(cmds), start))

        if step.layout == "columns":
            excel.paste_columns(workbook[step.tab], step.paste_cell, blocks)
        elif step.paste_cell is not None:
            excel.paste(workbook[step.tab], step.paste_cell, blocks)
        else:
            pass   # The step only runs its commands, such as clearing counters.
    return port_outputs


def _mark_failing_ports(workbook, port_outputs, limits):
    positions, notes = checks.failing_ports(port_outputs, limits)
    excel.mark_fails(workbook[templates.PASS_FAIL_TAB], templates.PASS_FAIL_CELL,
                     templates.NOTE_CELL, positions, notes)
    print(str(len(positions)) + " port(s) failed and are marked Fail in the Summary")


def _clears_counters(template_key):
    steps = templates.STEPS[template_key]
    clears = False
    for i in range(len(steps)):
        if steps[i].clears is True:
            clears = True
    return clears


def _usage():
    clearing = []
    never_clearing = []
    for key in templates.TEMPLATE_FILES:
        if _clears_counters(key) is True:
            clearing.append(key)
        else:
            never_clearing.append(key)
    return ("usage: python main.py " + "|".join(clearing) + " initial|final, "
            + "|".join(never_clearing) + ", or " + "|".join(checks.OVERNIGHT) + " overnight")


def _parse_args():
    # A switch that clears counters must be told the run, never assume it: a forgotten
    # "final" would clear them mid-test. One that never clears takes no word.
    args = sys.argv[1:]
    valid = False
    run = None
    if len(args) == 2 and args[1] == "overnight":
        valid = args[0] in checks.OVERNIGHT
        run = "overnight"
    elif len(args) == 2 and (args[1] == "initial" or args[1] == "final"):
        valid = args[0] in templates.TEMPLATE_FILES and _clears_counters(args[0]) is True
        run = args[1]
    elif len(args) == 1:
        valid = args[0] in templates.TEMPLATE_FILES and _clears_counters(args[0]) is False
    else:
        pass   # Anything else is a mistake, and gets the usage message below.
    if valid is False:
        raise SystemExit(_usage())
    return args[0], run


def _steps_to_run(template_key, run):
    # The test clears the counters once, at T=0. A final or overnight run reads the
    # Pre-FEC BER and FEC bins counted since then, so it must not clear them again.
    all_steps = templates.STEPS[template_key]
    steps = []
    for i in range(len(all_steps)):
        step = all_steps[i]
        if step.clears is False:
            steps.append(step)   # Runs on every run
        elif run == "initial":
            steps.append(step)   # Clears the counters at T=0
        else:
            pass                 # A final or overnight run leaves the clear out
    return steps


def _run_on_switch(template_key, run, workbook):
    steps = _steps_to_run(template_key, run)
    connection = ssh.create_connection(SWITCHES[template_key])
    try:
        prompt = ssh.get_prompt(connection)
        port_outputs = _run_steps(connection, workbook, prompt, steps)
    finally:
        ssh.close(connection)
    return port_outputs


def _save_copy(template_key, run, workbook):
    RESULTS_FOLDER.mkdir(parents=True, exist_ok=True)
    name = template_key
    if run is not None:
        name = name + "-" + run
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    result_file = RESULTS_FOLDER / (name + "_" + timestamp + ".xlsx")
    workbook.save(result_file)
    print("Saved", result_file)
    return result_file


def main():
    template_key, run = _parse_args()
    workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES[template_key])
    port_outputs = _run_on_switch(template_key, run, workbook)
    limits = checks.limits_for(template_key, run == "overnight")
    _mark_failing_ports(workbook, port_outputs, limits)
    result_file = _save_copy(template_key, run, workbook)
    os.startfile(result_file)


if __name__ == "__main__":
    main()