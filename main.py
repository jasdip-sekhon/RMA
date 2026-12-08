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


def _step_summary(tab, count, start):
    # "==" makes the step lines easy to find among the switch output.
    seconds = round(time.monotonic() - start)
    return "== " + tab + ": " + str(count) + " commands, " + str(seconds) + " s"


def _run_steps(connection, workbook, prompt, steps):
    outputs = []
    for i in range(len(steps)):
        step = steps[i]
        start = time.monotonic()
        cmds = excel.get_cmds_from_excel(workbook, step.tab, step.commands)

        blocks = []
        for j in range(len(cmds)):
            lines = ssh.run(connection, cmds[j])
            _print_like_terminal(prompt, cmds[j], lines)
            block = excel.format_output(prompt, cmds[j], lines, step.special, j == 0,
                                        step.lines_per_port)
            blocks.append(block)
            if step.check is not None:
                outputs.append(checks.PortOutput(step.check, j + 1, lines, step.lines_per_port))
        print(_step_summary(step.tab, len(cmds), start))

        if step.special == "columns":
            excel.paste_columns(workbook[step.tab], step.paste, blocks)
        elif step.paste is not None:
            excel.paste(workbook[step.tab], step.paste, blocks)
        else:
            pass   # The step only runs its commands, such as clearing counters.
    return outputs


def _mark_fails(workbook, outputs, limits):
    positions, notes = checks.failing_ports(outputs, limits)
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
        outputs = _run_steps(connection, workbook, prompt, templates.TEMPLATES[template_key])
    finally:
        ssh.close(connection)
    return outputs


def _save_copy(template_key, overnight, workbook):
    RESULTS_FOLDER.mkdir(parents=True, exist_ok=True)
    name = template_key
    if overnight:
        name = name + "-overnight"
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out = RESULTS_FOLDER / (name + "_" + timestamp + ".xlsx")
    workbook.save(out)
    print("Saved", out)
    return out


def main():
    template_key, overnight = _parse_args()
    workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES[template_key])
    outputs = _run_on_switch(template_key, workbook)
    _mark_fails(workbook, outputs, checks.limits_for(template_key, overnight))
    out = _save_copy(template_key, overnight, workbook)
    os.startfile(out)


if __name__ == "__main__":
    main()