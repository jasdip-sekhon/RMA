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


def _parse_args():
    args = sys.argv[1:]
    normal = len(args) == 1 and args[0] in templates.TEMPLATE_FILES
    overnight = len(args) == 2 and args[0] in checks.OVERNIGHT and args[1] == "overnight"
    if not normal and not overnight:
        raise SystemExit("usage: python main.py " + "|".join(templates.TEMPLATE_FILES)
                         + ", or " + "|".join(checks.OVERNIGHT) + " overnight")
    return args[0], overnight


def _run_on_switch(template_key, workbook):
    connection = ssh.create_connection(SWITCHES[template_key])
    try:
        prompt = ssh.get_prompt(connection)
        port_outputs = _run_steps(connection, workbook, prompt, templates.STEPS[template_key])
    finally:
        ssh.close(connection)
    return port_outputs


def _save_copy(template_key, overnight, workbook):
    RESULTS_FOLDER.mkdir(parents=True, exist_ok=True)
    name = template_key
    if overnight:
        name = name + "-overnight"
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    result_file = RESULTS_FOLDER / (name + "_" + timestamp + ".xlsx")
    workbook.save(result_file)
    print("Saved", result_file)
    return result_file


def main():
    template_key, overnight = _parse_args()
    workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES[template_key])
    port_outputs = _run_on_switch(template_key, workbook)
    _mark_failing_ports(workbook, port_outputs, checks.limits_for(template_key, overnight))
    result_file = _save_copy(template_key, overnight, workbook)
    os.startfile(result_file)


if __name__ == "__main__":
    main()