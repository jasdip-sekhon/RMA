# CLAUDE.md — RMA

## What this is

Automates the manual RMA test loop for optical transceivers on Arista EOS switches.
Today an engineer goes through an Excel template tab by tab: copy the tab's commands,
paste them into an SSH session (PuTTY), copy the output, and paste it back into the tab.
Formulas in the workbook (Summary, SN/Link/BER/Temp columns) then pick values out of the
pasted output **by fixed row position**.

This tool does the same thing: open SSH, run each tab's commands in order, and paste the
output into a copy of the template **exactly where a human would paste it**, so every
existing formula keeps working. It is a straightforward, sequential, deterministic script.
Keep it that way: no frameworks and no plugin layers. The only judging is in `checks.py`,
which marks failing ports `Fail` against the user's specs (see *Pass/Fail rules*).

One switch per data rate:

| Key  | Platform         | Template file (starts with)                       |
| ---- | ---------------- | ------------------------------------------------- |
| 200G | TH4 (7060DX4-32) | `TH4_Arista_command_for_200G_2-FR4_...TEMPLATE` |
| 400G | DX5 (7060DX5-32) | `DX5_Arista_command_for_400G_FR4_...TEMPLATE`   |
| 800G | TH5              | `TH5_Arista_command_for_800G_...TEMPLATE`       |
| 800G-SONIC | NVIDIA SN5640, SONiC 202412 | `SN5640 SONiC command for 800G testing_TEMPLATE` |

The SONiC switch is `device_type: linux` (192.168.11.213). The `__main__` block in `ssh.py`
connects to it for a quick SSH check. See *SONiC (800G-SONIC)* below.

## Requirements

### Functional — what the tool must do

- **One SSH session per run.** Connect once, run every step, disconnect in `finally`.
  No per-command connect/disconnect.
- **Output identical to a manual paste.** Same rows, same echo lines, same order as a
  PuTTY paste, so the workbook's fixed-position formulas keep working (see
  *Paste format rules*).
- **Never overwrite the template.** Save a new `<key>-<run>_<YYYYmmdd_HHMMSS>.xlsx`
  (e.g. `200G-initial_20261123_143005.xlsx`, or `800G-SONIC_...` with no run word) in `RESULTS_FOLDER` (`Documents\RMA results`), then open it
  in Excel; the masters in `templates/` are only ever read.
- **Fail loudly, no retries.** Any connection, enable, or command failure raises an
  ordinary exception (naming the host or command) that stops the run with a traceback.
  Helpers never call `SystemExit`; only `main.py` decides how the run ends. Never retry,
  never skip and carry on.
- **Mark failing ports.** Write `Fail` in the Summary's Pass/Fail column for each port
  that fails a spec. Leave passing ports and ports with no module blank.
- **Support all four templates:** 200G (TH4), 400G (DX5), 800G (TH5) and 800G-SONIC
  (SN5640), chosen on the command line (`python main.py 200G initial`); the file comes
  from `TEMPLATE_FILES`. A key with a `clears=True` step must take `initial` or `final`,
  with no default, so a forgotten word can't clear the counters in the middle of a long
  test. A key with none (800G-SONIC) takes no word, since both would send the same
  commands. The keys of `checks.OVERNIGHT` also take `overnight`.

### Environment

- Python 3.10+ (pytest 9 and current netmiko 4.x need it)
- netmiko 4.x (needed for `ReadTimeout`)
- openpyxl 3.1+
- SSH access to the lab switches
- Excel, to open and save the output once (recalculates formulas) before sharing

## Architecture

### Run flow

```
python main.py 200G|400G|800G initial|final,  800G-SONIC,  or 800G|800G-SONIC overnight
        │
        ▼
_parse_args()                        key, run; anything else → usage message (SystemExit)
        │
        ▼
load_workbook(TEMPLATE_FILES[key])   formulas kept; original never written
        │
        ▼
create_connection(SWITCHES[key])     one session for the whole run
get_prompt(connection)               e.g. "7060DX4-32-F#"
        │
        ▼
_steps_to_run(key, run)              STEPS[key], minus the clears=True rows unless initial
        │
        ▼
_run_steps: for each step (a Step dataclass) in those steps:      in run order
    cmds = read_commands(wb, step.tab, step.command_cells)    commands may name a tab
    for j in range(len(cmds)):
        lines = run(connection, cmds[j])      timeout → RuntimeError naming the command
        blocks.append(format_output(prompt, cmds[j], lines, step.layout, j == 0,
                                    step.lines_per_port))
        if step.check: port_outputs.append(PortOutput(step.check, j + 1, lines, ...))
    paste_cell None   → nothing pasted (run only)
    layout "columns"  → paste_columns(wb[step.tab], step.paste_cell, blocks)
    otherwise         → paste(wb[step.tab], step.paste_cell, blocks)   blocks stacked down one column
        │
        ▼
ssh.close(connection)                in finally
        │
        ▼
_mark_failing_ports(workbook, port_outputs, limits_for(key, run == "overnight"))  → failing_ports → mark_fails
        │
        ▼
save RESULTS_FOLDER/<key>[-<run>]_<YYYYmmdd_HHMMSS>.xlsx
        │
        ▼
os.startfile(result_file)            opens it in Excel, which must save it once
```

### File boundaries

| File             | Knows about                                                                | Must never touch                                               |
| ---------------- | -------------------------------------------------------------------------- | -------------------------------------------------------------- |
| `main.py`      | CLI args, `SWITCHES`, run order, opening and saving the workbook         | netmiko directly, cell positions or paste formatting           |
| `templates.py` | each template's file (`TEMPLATE_FILES`) and step table (`STEPS`)       | openpyxl, SSH, the disk; it is plain data only                 |
| `excel.py`     | openpyxl workbook/worksheet objects: reading commands, formatting, pasting | SSH, the disk (never opens or saves files), choosing a template |
| `ssh.py`       | netmiko: connecting, enable, getting the prompt, running one command, closing | Excel, templates, the disk, retries                         |
| `checks.py`    | the pass/fail specs, and which ports fail them, from the raw output lines  | openpyxl, SSH, the disk, cell positions                        |

Only `ssh.py` imports netmiko. Only `main.py` opens or saves files.

### Import direction

```
main.py ──► templates.py
        ├─► excel.py
        ├─► ssh.py
        └─► checks.py
```

Imports run one way. `templates.py`, `excel.py`, `ssh.py` and `checks.py` never import
each other or anything from `main.py`. Because each of them depends on nothing else in the
project, each can be tested on its own: `excel.py` with an in-memory workbook,
`templates.py` by reading its rows against the workbook, `ssh.py` against one switch, and `main.py`
with a fake connection that replays recorded output (see *Testing*). A change in one
file never has to be chased backwards into another.

## Coding rules (from the user — follow them)

- **One purpose per file.** *(Single Responsibility Principle; high cohesion)*
- **Imports run one way**, so a change is never chased backwards:
  `main -> {templates, excel, ssh, checks}`. None of those four import each other or
  anything back from `main`. Only `ssh.py` imports netmiko. *(Acyclic Dependencies
  Principle; layered architecture)*
- **Before splitting** a group of code into its own file, check the group calls nothing
  outside itself. Split only when that holds (then the split is mechanical); otherwise don't.
  *(low coupling)*
- The user prefers simple and explicit over clever. *(KISS; "Explicit is better than
  implicit", Zen of Python)* Propose, don't add, extra features. *(YAGNI)*
- The user is reviewing the code **one file at a time**. Work on the file being discussed;
  don't rewrite other files unless asked.

### Style

- **C-like Python.** Index loops (`for i in range(len(x))`), plain `if` blocks, `while`
  loops, sentinel values, string concatenation. No list comprehensions, for/else,
  recursion, `next(...)`, walrus, or several nested calls on one line. One short
  `a or (b and c)` condition is fine when it reads as one sentence. *(house style; no
  common name)*
- **Short functions, one job each.** Short and plain beats long and spelled out; if a
  function feels long, look for a simpler shape before adding helpers. *(Single
  Responsibility Principle, at function level)*
- **Plain functions and data.** No frameworks or abstraction layers, and no classes with
  behaviour. The one kind of class allowed is a data-only `@dataclass(frozen=True)` with
  no methods, like a C++ struct. Fixed facts (steps, switches, template files) live in
  tables, not in `if template == ...` branches. A step row is a `Step` dataclass, read as
  `step.tab`, `step.paste_cell`, etc. Write optional types as `Optional[str]`, as the code
  already does. *(table-driven methods / data-driven design; Unix Rule of Representation)*
- **Each file imports what it uses itself.** Python imports are not inherited; never
  reach through another module (`excel.openpyxl`). Drop imports nothing uses.
  *(Include What You Use)*
- **Follow PEP 8 naming and layout.** `snake_case` functions and variables, `UPPER_CASE`
  module-level constants (`SWITCHES`, `STEPS`), leading `_` for helpers used only in
  their own file, 4-space indents, two blank lines between top-level functions.
  *(PEP 8)*
- **Name a function for what it does or what it returns.** A function that does something
  gets a strong verb and its object (`_save_copy`, `paste_columns`). A function that only
  returns a value is named after the value (`failing_ports`, `_note_text`), like `len()`.
  Avoid vague verbs such as `handle`, `process`, `do` or `manage`. Use each verb in one
  sense (`read` is the workbook, `run` is the switch). Don't repeat the module's name:
  `excel.read_commands`, not `excel.read_commands_from_excel`. Name data for what it
  holds, not where it came from (`command_cells`, not `commands`, for `"B3:B34"`).
  *(McConnell, Code Complete §7.3; Martin, Clean Code ch. 2)*
- **Lines are at most 99 characters**, the longer limit PEP 8 allows when a team agrees
  on it. The exceptions are the rows of the `SWITCHES` and `STEPS` tables, which keep
  one entry per line so their columns line up. *(PEP 8, Maximum Line Length)*
- **Comments explain why, not what.** See *Writing* below.

### Safety rules (MISRA C principles that carry over to Python)

- **No recursion.** *(MISRA 17.2)*
- **Every loop is bounded:** it runs over a fixed list or range, or a `while` whose index
  only grows toward a fixed limit. *(MISRA Dir 4.1 intent)*
- **Every variable is set before it is used,** on every path. *(MISRA 9.1)*
- **Explicit comparisons:** `if x is not None`, `if layout == "header"`, `while i < n`;
  don't rely on truthiness of strings, lists, or numbers. *(MISRA 10.x / 14.4 intent)*
- **One statement per line; no side effects inside conditions.** *(MISRA 13.x)*
- **Single point of exit:** one `return`, at the end of the function. Set a result
  variable in each branch and return it once. Raising an exception is allowed anywhere.
  *(MISRA 15.5)*
- **Every `if … elif` chain ends with `else`,** so the last case is visibly thought about.
  When that case needs no action, write `else: pass` with a comment saying why. That
  isn't a dead branch. *(MISRA 15.7)*
- **No unused code or data:** no dead branches, unused functions, variables, imports, or
  table entries. *(MISRA 2.2, 2.3)*
- **Every error is handled or raised:** never ignore a failure or a return value that
  signals one. *(MISRA Dir 4.7, 17.7)*

### Design

- **`main()` reads as an outline**: parse args, load, run on the switch, save. Details go
  in named helpers; don't add a helper that only forwards a call unless a boundary rule
  requires it. *(stepwise refinement / top-down design; Stepdown Rule; Composed Method)*
- **Netmiko lives only in `ssh.py`.** `main.py` never calls a Netmiko method directly,
  even on the `connection` object it holds; add a small `ssh` function instead (e.g.
  `ssh.get_prompt`). `main.py` treats `connection` as an opaque handle. *(information
  hiding; wrapping a third-party library / Adapter pattern)*
- **Errors: helpers raise ordinary exceptions** naming the host or command
  (`RuntimeError`, `ValueError`, or netmiko's own). Only `main.py` may use `SystemExit`,
  e.g. for the usage message. No retries. *(fail fast)*
- **No defensive checks for things that can't happen.** The templates are fixed, so don't
  validate tab names, blank cells, or formula shapes. Check only what can change at run
  time, such as switch output (e.g. the missing `Port` header). *(validate at the
  boundaries; YAGNI)*
- **Testable without a switch.** Functions that talk to the switch take the connection as
  an argument (`_run_steps(connection, ...)`) so tests can pass a fake. *(dependency
  injection; test doubles / fakes)*
- **Design patterns in use** (keep to these; don't add new ones without asking):
  table-driven design (`STEPS`, `TEMPLATE_FILES`, `SWITCHES`, `LIMITS`), adapter/wrapper
  (`ssh.py` around Netmiko), dependency injection (`_run_steps(connection, ...)`), a
  pipeline (read commands → run → format → paste), and `main()` as an outline.
- **Each fact lives in one place.** The data-rate keys (`200G`, `400G`, `800G`,
  `800G-SONIC`) appear in four tables: `SWITCHES` in `main.py`, `TEMPLATE_FILES` and
  `STEPS` in `templates.py`, and `LIMITS` in `checks.py`. Adding or renaming a rate
  means updating all four (a test checks `LIMITS` has a row for every template). Don't copy a fact
  (a cell, a range, a host) into a second place. *(single source of truth; DRY)*
- **Pin dependency versions** in `requirements.txt` to the major versions known to work
  (`netmiko>=4,<5`, `openpyxl>=3.1,<4`), so a fresh `pip install` can't pull a breaking
  release. *(pinned dependencies)*

### Writing code comments

- **Comment only what the code can't say.** That means why something is done, which
  formula reads a cell, or a surprise in the switch output. If a comment repeats the
  code, delete it. *(Ousterhout, A Philosophy of Software Design, ch. 13)*
- **Block comments are complete sentences. Inline comments can be short labels**, such
  as `# Pre-FEC BER` or `# N2 = G3 .. G65` in a table. Keep comments up to date with the
  code. *(PEP 8, Comments)*
- **A small diagram is fine** when it shows something more clearly than words, like the
  prompt and command layout above `format_output`.
- **Few comments.** Don't spend effort polishing the wording of a comment. Spend it on
  whether the comment is needed at all.

### Writing the README and docs

- **Plain sentences.** Short, everyday sentences in the second person and present tense.
  Avoid semicolons, colon chains and clipped labels like "Note:". Read it over once
  against the 7 Cs (clear, concise, concrete, correct, coherent, complete, courteous) as
  a final check. *(Google developer documentation style guide; plain language, ISO 24495-1)*
- **The README is for the people who run the tool, and stays short.** Order it the way
  they work through it: what it is, setting up a new PC, running it, the output, and what
  to do when something goes wrong. It ends with a short note for developers: how to run
  the tests, and a pointer to this file. The file layout, design detail and specs stay
  here. *(README best practice)*
- **Concrete and correct.** Use real commands, file names and error messages, and check
  each one against the code or a real run before writing it down.
- **No secrets, and no facts copied from the code.** No passwords. Point to where a fact
  lives (`SWITCHES` in `main.py`) instead of repeating it, so it can't go stale.
- **Keep the README current.** Any change to how the tool is set up or run, what it
  saves, or what an error message says needs the README updated in the same commit.

## Layout

```
RMA/
├── main.py          # SWITCHES, RESULTS_FOLDER + main(): open template, connect, run steps, save copy, open it
├── templates.py     # per template: its .xlsx file, where each tab's commands are, where output goes
├── excel.py         # read commands from the workbook, shape output, paste it back
├── ssh.py           # netmiko connection + run one command
├── checks.py        # the pass/fail specs, and which ports fail them
├── requirements.txt # netmiko, openpyxl, pytest
├── pytest.ini       # tells pytest the tests are in tests/ and the code is in this folder
├── templates/       # blank .xlsx masters (never written to by a run)
└── tests/
    ├── fakes.py         # fake switch pieces shared by more than one test file
    ├── test_excel.py    # one test file per module
    ├── test_checks.py
    ├── test_ssh.py
    ├── test_templates.py
    ├── test_main.py     # main.py, except _run_steps
    ├── test_run_steps.py  # every template's steps on a fake switch
    ├── test_run_steps_sonic.py  # the 800G-SONIC template on a fake SONiC switch
    ├── test_replay.py   # recorded real output replayed through _run_steps
    └── data/            # 400G_sample.xlsx, 800G_sample.xlsx (masters with sample output)
```

Results go outside the repo, to `RESULTS_FOLDER` in `main.py` (`Documents\RMA results`).

## Paste format rules (why the formulas work)

The output must look like a PuTTY paste, row for row; formulas read it by fixed row.

- Default: each command contributes an echo line (`prompt + command`, rebuilt because
  netmiko strips it) followed by its output.
- `"skip_first_echo"` (200G Step-6, 400G Step-7): no echo line for the first port.
  200G Step-6 formulas read every 21st row (P2 = D2, P3 = D23, …), so `sho int` must print
  exactly 20 lines per port (confirmed on the real 200G switch).
- `"header"` (Step-5, 400G Step-3): no echo line; output starts at the `Port …` line.
- `"columns"` (800G Result-5): one port per column group, 5 columns apart, each starting at
  row 5 (B5, G5, L5 … FA5) with echo + histogram. Rows 2–4 of each group (SN formula,
  `PORT-n` label, command text) are never written.
- 800G reads every command from `Test command` (`command_cells` like `"Test command!D3:D34"`);
  each `EtN/1-$` command covers 8 lanes. Lines per port: Result-1 8 (matches its `CH-1..8`
  labels), Result-2 1 (Summary F reads B3, B5 … B65), Result-3 **2** (`grep -i SN` also
  matches the `Lane SNR(dB)` line; Result-5 row 2 reads B3, B6 … B96 for the Summary's SN),
  Result-4 16 (TX + RX per lane).
- Never write a cell whose value starts with `=`.
- **Never add or drop a line inside a block:** one missing/extra line shifts every later
  port, and the Summary silently pairs results with the wrong SN.
- **`lines_per_port` is exact.** It defaults to 1. A step whose output can be any length
  (a histogram) opts out with `None`; `header` steps are never checked. Only 400G Step-7
  and 800G Result-5 use `None`, and 200G Step-6 states its 20.
- **Too many lines stop the run** with a `ValueError` naming the command and both counts.
  One extra line would shift every later port, and the Summary would pair results with
  the wrong SN. New rows are checked unless someone deliberately writes `None`.
- **One exception, empty ports:** a command that prints fewer lines than the step's
  `lines_per_port` (1 for `None` steps) is treated as an empty port: its whole block
  becomes that many placeholder lines `" "`, so later ports stay aligned and the Summary
  shows a blank for that port. This covers "nothing printed" and partial output (no
  module on 800G: `grep -i SN` prints only the `Lane SNR` line, 1 of 2); the partial
  lines are dropped. It is `" "`, not `""`: openpyxl saves `""` as an empty cell, which
  Excel formulas show as `0`. Doesn't apply to `"header"` steps (missing header → error).
- **Switch errors stop the run:** `ssh.run` raises `RuntimeError` if any output line
  starts with `% ` (how EOS reports a failed command, e.g. `% Invalid input`), so an
  error is never pasted as data or blanked as an empty port.

## Pass/Fail rules

- A step's `check` names what `checks.py` judges in its raw output (the lines from
  `ssh.run`, before echo lines or placeholders are added). A port fails if any of its
  lines fails, so one bad lane fails an 800G port.
- The limits are in `checks.LIMITS`, one row per data rate: `ber`, `power_db`, `temp_c`,
  `fec_bin` and `snr_db`. A limit the rate measures but has no spec for yet is `None`,
  and one it doesn't measure is left out. A test fails if any step's check would use
  either. Each master's yellow rules must use its own row's numbers.
  - `"ber"`: last word of the line `>= ber` (1E-06). EOS adds `*` to a reading taken
    after the link lost lock (`1.20E-04*`, seen on the 800G switch), so `checks.py` and
    the BER yellow rules (200G and 400G Summary G and Step-4 O, 800G Result-1 B) drop it
    before reading the number.
  - `"link"`: the third word of `Interface state ...` isn't `up`.
  - `"protocol"`: a line says `line protocol is` but not `line protocol is up`. Other
    `sho int` lines pass.
  - `"connected"`: a 400G `sho int sta` line doesn't contain the word `connected`.
  - `"dom"`: a DOM line's temperature (word 2) is `>= temp_c` (70 C), or its Tx
    and Rx (words 5 and 6) are `power_db` (2 dB) or more apart. 200G and 400G.
  - `"snr"`: 800G Result-1 K, `SNR   23.67 dB`. Word 2 `<= snr_db` (20 dB) fails, so
    only above 20 passes.
  - `"case_temp"`: the number in `Case temperature  48.95 C` is `>= temp_c`. 400G
    Step-6 and 800G Result-2.
  - `"sonic_temp"`: the number after `Temperature:` (`53.117C`) is `>= temp_c`.
  - `"sonic_ber"`: word 6 of a SONiC `fec-stats` line (`FEC_PRE_BER`) `>= ber`.
  - `"sonic_link"`: word 8 of a SONiC `interfaces status` line (`Oper`) isn't `up`.
  - `"lane_power"` (800G and 800G-SONIC): judged on the whole block, not line by line,
    because each lane's Tx and Rx are on separate lines. Both switches print the lanes in
    order, so the nth Tx pairs with the nth Rx. SONiC prints `RX1Power: 1.804dBm` .. RX8,
    then TX1 .. TX8. Arista 800G prints `Optical TX power  1.51 dBm` then `Optical RX
    power  1.69 dBm` for each lane, with no lane number. Passes only when Tx and Rx are
    less than 2 dB apart, so exactly 2 fails. On the recorded 800G sample, Et21 lanes 5-8
    and Et58 lanes 1-4 fail (Rx 3 to 5 dB below Tx).
  - `"fec_bins"`: a histogram line `BinN` or `BINN` with N `>= fec_bin` and a
    codeword count above 0. The header and port lines pass. 800G allows bins 0 to 4
    (`fec_bin` 5). 400G allows bins 0 to 7 (`fec_bin` 8), and its chip prints `Bin0-7`
    as one line, which reads as bin 0 and passes.
  - `"module"`: the SN step. A port whose SN output is shorter than `lines_per_port` has
    no module, and is never marked `Fail`, even though its link reads down.
- `"connected"` and `"dom"` are tables of every port, so each line's `EtN/` gives the
  port. That equals the position only because 200G and 400G test ports 1 to 32 in order.
- **Three runs** (`initial`, `final`, `overnight`), each with its own launcher, `Run 800G
  initial.bat` and so on. The test procedure clears the counters once at T=0 and collects
  at T=final. `clear phy counters` resets the Pre-FEC BER (an average since the clear) and
  the FEC histogram, checked on the 800G switch. So only `initial` runs the steps marked
  `clears=True` (200G and 400G Step-2, 800G's first `Test command` row), and `final` and
  `overnight` collect what built up since. SONiC has no clear step, so it takes no
  `initial` or `final` word: `Run 800G SONiC.bat` runs `python main.py 800G-SONIC`.
- **Overnight runs** (800G and 800G-SONIC) judge with `checks.limits_for(key, True)`: the
  rate's `LIMITS` row with `checks.OVERNIGHT` laid over it. Overnight allows 800G FEC
  bins 0 to 5 (`fec_bin` 6). 200G and 400G have no overnight rule, so their long tests
  end with `final`. The masters' yellow rules stay at the normal
  limit, so a bin 5 line is yellow on an overnight run although its port isn't `Fail`.
- Positions count in test order, so Summary row = position + 1 on every template.
- Passing ports and ports with no module stay blank. A person can type over any cell.
- A line a check can't read (no number where one should be) raises Python's own
  `ValueError` and stops the run, so a change in the switch output is never hidden.

## SONiC (800G-SONIC)

- The switch is an NVIDIA Spectrum-5 SN5640 (HwSKU `Mellanox-SN5640-C512S2`) on
  SONiC.20241212.56, not the Arista TH5. It has 64 OSFP cages, each split 8 x 100G. Cage
  N is alias `etpN` (lanes `etpNa` to `etpNh`), interfaces `Ethernet{8(N-1)}` to `+7`.
- All 64 cages are tested, so its Summary has 64 rows (Pass/Fail D2:D65).
- It is a Linux shell, so every command greps its output to a fixed line count: BER and
  link 8 lines per cage, temperature and SN 1, Tx/Rx power 16 (RX1-8 then TX1-8). The
  histogram (lane 1 of each cage) has no grep, so it ends in `| cat` in case SONiC pages
  it. Output piped through grep is never paged.
- An empty cage still lists its 8 lanes in `fec-stats` (BER `0`) and `interfaces status`
  (`down`), but the transceiver greps print nothing. So the SN step (`"module"`) finds it
  empty and it is never failed. In the workbook, the BER and link tables (and so Summary
  G and H) are blank for a cage whose `Serial Number` value is blank, and its down lanes
  in the pasted `Link Status` output are not yellow.
- SONiC's `FEC_PRE_BER` is a live rate, so there is no clear-counters step.
- SONiC's FEC histogram counts from the moment the port's link comes up, so T=0 is when
  the module is plugged in. On 2026-12-17, Ethernet32's Bin0 matched the seconds since its
  last link-up in the syslog (Nov 30 11:26:55) to within 48 s of 17 days, on a switch up
  since August. SONiC 202411 has no clear for it: `show interfaces counters
  fec-histogram` reads the raw hardware counters, and only newer releases make
  `sonic-clear counters` hide them. Never run `sonic-clear counters` as admin on this box.
  It saves a per-user snapshot, and while that exists `fec-stats` drops its
  `FEC_PRE_BER` columns, which breaks the `sonic_ber` check. `portstat -d` removes it.
- Every SONiC `show` command is slow on the switch, and just as slow for all 514
  interfaces as for one: `fec-stats` about 6 s, `interfaces status` 1.4 s, `transceiver
  eeprom` 0.6 to 0.9 s, `fec-histogram` 0.3 s. Netmiko adds only about 0.09 s. So the
  first step (Test command J3:J5, pastes nothing) saves `fec-stats`, `interfaces status`
  and `transceiver eeprom --dom` once to `/tmp/rma_fec.txt`, `/tmp/rma_status.txt` and
  `/tmp/rma_eeprom.txt`, and columns C to G grep each cage's lines from those files in
  about 0.09 s. Every cage's values then come from the same moment.
- The saved eeprom lists every lane, and each lane repeats its module's eeprom, so a
  cage's commands take lane 1's section with `sed -n '/^EthernetX: /,/^EthernetX+1: /p'`.
  Its grep output was checked to equal the per-port command's, for a cage with a module
  and for empty cages 1 and 64. `fec-histogram` is still run per cage (no saved form).
- Every command uses netmiko's default 10 s timeout. `fec-stats`, the slowest, took
  about 6 s with one module in. If it times out once all 64 cages are full, add
  `"read_timeout_override": 20` to `SWITCHES["800G-SONIC"]`.
- `ssh.run` stops on lines starting `% ` (EOS), and on SONiC's `Usage: `, `Error: ` and
  `-bash: `. A bad SONiC command was seen to print `Usage: show interfaces [OPTIONS] ...`.
- The master was built from scratch with openpyxl (it had no manual version). Its tabs
  are PORT Location, Summary, Test command (hidden), then one tab per measurement, named
  for what it holds, so
  nothing needs scrolling right: `Pre-FEC BER`, `Link Status`, `Temperature`,
  `Serial Number`, `TX RX Power` (Excel forbids `/` in tab names) and `FEC Histogram`
  (lane 1 of each cage). The Arista templates keep their own tab names.
  - **Test command** holds every command, one row per cage (columns C to H), plus the three
    save-once commands in J3:J5. It is hidden, like `META RMA CMD` on 200G and 400G. The
    tool still reads it, and anyone can unhide it.
  - **PORT Location** comes first, like the Arista tabs, and holds only the port grid,
    styled like 400G's (light blue `96DCF8`, centred, thin lines inside and a medium
    outline). It draws the front panel: 64 cages in 4 rows, numbered down each column
    (`Port 1` to `Port 4` in column B, 5 to 8 in C, up to 61 to 64 in Q), as the user
    described the SN5640.
  - **Summary** is styled like 400G's: blue headers (`A6CAEC`) for No., RMA #, SN,
    Pass/Fail and Note, green (`B4E5A2`) for Port #, Pre-FEC BER, Link Status and Temp,
    thin borders, 400G's widths and frozen B2. J, the worst Tx-Rx gap, is extra, because
    power is a SONiC check. G, H and J read the measurement tabs' tables and are yellow
    on a failure, and D is red for `Fail`. The colours are the 400G theme colours as
    Excel shows them, written as exact colours because this workbook's theme differs.
  - **Every measurement tab uses the 400G Step-1 layout,** so there are only three things
    to look at:
    - B: the command per cage, bold italic under an orange header. These are formulas
      pointing at Test command, like 200G/400G's step tabs and their hidden
      `META RMA CMD` tab, so a command lives in one place. `read_commands`
      follows them.
    - G: the pasted output, exactly as a person would paste it (green `Result` header).
    - M and N: a bordered per-cage table, `PORT #` (pink) and one value per cage pulled
      out of G by formulas. Lane tabs show each cage's worst lane: the highest BER, how
      many lanes are up (`8/8 up`), or the biggest Tx-Rx gap in dB.
    - Cage k's command and table row are both on row k + 3. B and G fit their longest
      command and pasted line (Excel AutoFit on real output), the empty columns between
      the areas are 1.5 wide, and each tab opens at 85%, so all three areas fit on one
      screen. Row 1 stays frozen.
  - The Summary reads the clean values from these tables, such as `IDPACC912513`, not
    the whole pasted line.
  - Borrowed from the Arista workbooks: frozen headers, the orange/green/pink header
    colours, bold italic commands, the 400G Step-1 layout with its per-port table, the
    hidden all-commands tab and PORT Location. Not borrowed: `TH5 start` (it holds a
    password).
  - Yellow rules, on both the tables (N3:N66) and the pasted output (G column) of
    `Pre-FEC BER`, `Link Status` and `TX RX Power`. The raw power rule compares each RX
    line with the TX line 8 rows below it, and each TX line with the RX line 8 rows
    above, relying on SONiC's RX-then-TX order. `checks.py` pairs by lane number instead.
- Checked against real output from cage 5 (PINEWAVE `T-OL8CNT-NME`, all lanes up, passing)
  by Excel and by `checks.py`. Not yet run end to end on the switch.

## Known template issues (flag, don't silently fix)

- **Fixed:** 200G and 400G clear lists skipped ports 5 and 25 (`et4/1`, `et24/1`
  duplicated) in `Step-2` and `META RMA CMD` col D. Corrected in the masters by editing
  only those cells' XML.
- **Fixed:** the 400G master held sample output in its paste columns (Step-1/3/4 col G,
  Step-5/6/7 col D, up to row 673), which `paste` (no clearing) would have left below
  shorter real output. Blanked by editing only those cells' XML; formulas, formatting and
  every other part unchanged. The original, with the sample, is `tests/data/400G_sample.xlsx`.
  All masters are now blank in their paste columns; keep them that way.
- **Not a typo:** the 800G port list goes `…17, 19, 21…` on purpose. On the lab switch,
  port 18 is a single 800G port (`Et18/2`–`8` inactive; the user thinks it may be
  damaged), while every tested port, 19 included, is split 8 × 100G. Changing 18 in
  briefly broke Result-1 (1 lane instead of 8) and was reverted. If port 18 is repaired
  and re-split, `Test command` row 12 and Result-5 `AU3`/`AU4` are the 10 cells to change.
- **Fixed:** the 800G master's Result tabs held sample output; blanked like 400G's
  (Result-5 rows 2–4 kept). The original is `tests/data/800G_sample.xlsx`.
- **Fixed:** the Summary `Pass/Fail` column (D2:D33) came pre-filled with `Pass` (400G also
  had `FAIL` and an old RMA number in B2). Blanked by XML edit, because a person types the
  verdict after checking the results.
- **Fixed:** the masters still showed their samples' results when opened directly, because
  Excel stores each formula's last answer and shows it without recalculating. Every
  formula's stored answer was removed (about 16,000 per Arista master, mostly the junk
  `=#REF!` cells) and each master's `calcPr` now has `fullCalcOnLoad="1"`. 400G also had
  the sample's port 14 coloured by hand (Summary D15 red, yellow on Step-3 M15:O15, Step-4
  M15:P15, Step-5 D59:I62, Step-6 K15:Q15) and its RMA number in Summary B3:B33; those are
  gone. Tests check every master for stored answers, the recalculate flag, and 400G's
  marks. Left on purpose: yellow on the hidden PORT-X and CMD reference tabs (200G, 400G),
  the 800G Result-1 `PORT` header and two cells on 800G's PORT Location map.
- **Fixed:** a blank Arista master showed `0` wherever a formula read an empty paste cell
  (Excel treats an empty cell as the number 0). The Summary and every Step/Result tab now
  have `showZeros="0"`. That is safe there because everything real on those tabs is text
  from the switch. The 200G and 400G Summary BER formulas start `IF(ISNUMBER(source),"",`
  so the 0 doesn't become the text "0". SONiC keeps zeros shown, as a real BER there can
  be 0.
- **Yellow highlights are conditional formatting in the masters**, added by XML edit
  (one yellow `dxf` in `styles.xml`). The code never colours cells. `checks.py` makes the
  Pass/Fail verdict with the same limits, and a test fails if the two disagree.
  The specs come from the user:
  - Pre-FEC BER `1E-06` or worse (any `xE-07` passes). Summary G (200G, 400G), and
    Result-1 B per lane on 800G, whose Summary has no BER column.
  - Link status not up. Summary H (200G `Interface state up`, 400G `connected`), and
    Result-1 F per lane on 800G.
  - 200G line protocol not `line protocol is up`. Summary I.
  - The 200G, 400G and Arista 800G Summaries show the value picked out of the step tab's
    line, not the whole line, so it fits its column and its yellow covers it: BER
    `2.50E-06` (the last word), 200G link `up`/`down` (word 3), 200G protocol the text
    after `line protocol is` (`up (connected)`), 400G link `connected`/`notconnect`
    (word 2), and case temperature `48.95` (word 3). Their yellow rules judge that value.
    An empty port's placeholder `" "` gives a blank.
  - Tx and Rx 2 dB or more apart (exactly 2 fails), or temperature 70 C or more. The
    DOM tab's lane rows on 200G and 400G, across D:J so the whole line is yellow. The
    formula reads `$D5`. It stops at J because a `PORT #` side table starts in column K.
  - The same rules on each step tab's one-line-per-port column: Step-3 and Step-4
    column O (200G, 400G) and 200G Step-6 column P.
  - 800G SNR of 20 dB or less, per lane: Result-1 K2:O289, on lines starting `SNR`.
  - Case temperature 70 C or more, on lines containing `Case temperature`: 400G Step-6
    P (its header says `Line Protocol`, but it holds the case temperature) and Summary
    I, 800G Result-2 B:F and Summary F, and SONiC `Temperature` G and N and Summary I.
  - A pasted line spills across the empty columns to its right, so each rule on pasted
    output covers those columns too and reads the line from its first column (`$B2`,
    `$D5`), so the whole line turns yellow: 800G Result-1 B:E (BER), F:J (link), K:O
    (SNR), Result-2 and Result-4 B:F, and 400G Step-7 D:J. On 800G Result-5 each cell
    reads its 5-column group's first column, `INDEX($A5:$FE5,1,COLUMN()-MOD(COLUMN()-2,5))`.
    SONiC's G column is wide enough for its lines, so its rules stay on G.
  - Each rule reads the number or word out of the pasted line, so it goes blank, not
    yellow, for echo lines, headers and empty ports. `tests/test_templates.py` checks
    the rules are present. Excel's colouring was checked by hand on real and sample
    output.
  - FEC histogram bin 5 or higher with a count above 0, on the bin's own line: 800G
    Result-5 B5:FE400 (every column group, with room for a hand paste lower down) and
    SONiC `FEC Histogram` G. On 400G, bin 8 or higher: Step-7 D2:J700. Both use the same formula text, which reads the bin number
    after `Bin` (case doesn't matter in Excel) and the count, its second word.
  - A typed `Fail` in Summary D2:D33 turns **red** (a second, red `dxf`), matching how
    people mark failures by hand. The comparison ignores case and spaces. `Pass` stays
    plain.
  - 800G Tx and Rx 2 dB or more apart: Result-4 B2:F600. A TX line is compared with the
    RX line below it, and an RX line with the TX line above it, so both lines of a bad
    lane are yellow.
- 800G `Test command` col H alternates `grep -i Interface` / `grep -i  Interface` (one or
  two spaces) by row; harmless to EOS, sent verbatim.
- `Et1/1-$` in TH5/DX5 commands is a native EOS range (one command returns all lanes);
  send verbatim.
- TH4 Summary has ~15,600 junk `=#REF!` cells far right (col YD+); harmless.
- openpyxl drops cached formula values and calcChain on save; workbook must be opened
  and saved once in Excel before sharing. Images/formatting survive (verified).

## Testing

**Unit tests:** in `tests/`, one file per module, run from the `RMA` folder with `pytest`
(install once with `pip install -r requirements.txt`). Plain test functions and `assert`,
no classes; one behaviour per test, named after it; fakes are plain functions in a
`SimpleNamespace`. A helper used by one test file stays in that file. Only helpers used by
several files go in `tests/fakes.py`, which test files import by name (`from fakes import
...`). No `conftest.py`, so every helper a test uses is visible in its imports.
Tests may import netmiko (to fake its errors); app code still may not, outside `ssh.py`.
Add a `_run_steps` test for each new row in `STEPS`. Run `pytest` after every change.

**Test first (TDD: red → green → refactor).** For any new behaviour or template row:
1. **Red:** write the test first (e.g. the cells a new step's formulas read, found by
   inspecting the tab) and run it; it must fail for the expected reason.
2. **Green:** write the smallest change that makes it pass (e.g. add the `STEPS` row).
3. **Refactor:** tidy the code with all tests still passing.

Every function with behaviour of its own has a test, including error paths (e.g. enable
failure disconnects and re-raises; a bad argument prints the usage message). Prove a new
test can fail before trusting it.

**Replay tests** (in `tests/test_replay.py`, part of every `pytest` run): real output a person
pasted from a real switch is split back into (command → output lines) at the echo lines,
replayed through `_run_steps` into the blank master by a fake switch, and every Summary
cell is followed through its formulas to the cell it finally reads, which must equal the
sample. Each Summary formula only reads its source cell (copying it, or picking a word out
of it), so equal source cells mean an equal Summary, and no Excel recalculation is needed.

- 400G: `tests/data/400G_sample.xlsx`, Summary C, F, G, H, I → **0 mismatches of 160**.
- 800G: `tests/data/800G_sample.xlsx` (Result-2, Result-3), Summary C, F, G → **0 of 96**.
  Confirms on real output: 400G case temp is 1 line per port; 800G SN is 2 lines
  (`Transceiver SN` + `Lane SNR`) per port with a module.
- 200G: no recorded workbook in the project (`200G_FR4_158pcs_RMAIW20260907001_LOT1_
  initial.xlsx` is elsewhere), so no replay test; the real 200G run filled all 32 ports.
- Still unverified with modules present: 800G Result-1 8 lanes and Result-4 16 lines on
  every port (the sample shows them, but those tabs are read by people only).
