# RMA

Runs the RMA transceiver test on a lab switch and fills in a copy of the Excel template.
It sends each tab's commands over SSH and pastes the output where you would paste it
from PuTTY, so the formulas and the Summary work as before.

## Set up a new PC

1. Install [Python](https://www.python.org/downloads/) 3.10 or later (tick **Add
   python.exe to PATH**) and [Git for Windows](https://git-scm.com/download/win).
2. In PowerShell:

   ```powershell
   cd $HOME\Documents
   git clone https://github.com/jasdip-sekhon/RMA.git
   ```

3. Double-click `Setup.bat` in the `RMA` folder. It installs what the tool needs and runs
   the tests, which should all pass. Don't copy `.venv` from another PC.
4. Join the lab network (`Innolight-Lab`). The switch addresses are in `SWITCHES` in
   `main.py`.

To update, run `git pull` in the `RMA` folder, then double-click `Setup.bat` again.

## Run

Double-click the file for your switch and run:

| Switch | Single test, or start of a long test | End of a short test | End of an overnight test |
| ------ | ------------------------------------ | ------------------- | ------------------------ |
| 200G | `Run 200G initial.bat` | `Run 200G final.bat` | |
| 400G | `Run 400G initial.bat` | `Run 400G final.bat` | |
| 800G (Arista) | `Run 800G initial.bat` | `Run 800G final.bat` | `Run 800G overnight.bat` |
| 800G SONiC | `Run 800G SONiC.bat` | `Run 800G SONiC.bat` | `Run 800G SONiC overnight.bat` |

The `initial` run clears the counters. The `final` and `overnight` runs don't, so their
Pre-FEC BER and FEC histogram cover the whole time since the initial run. Don't run
another `initial` in between.

SONiC can't clear its counters. Its FEC histogram starts from zero when the module's
link comes up, so the test starts when you plug the module in.

The `overnight` run allows FEC bins 0 to 5 instead of 0 to 4. Bin 5 still shows yellow,
so go by the Pass/Fail column.

A run takes a few minutes and shows every command as it goes. From a terminal, use
`.venv\Scripts\python.exe main.py 400G initial` (or `final`, `overnight`). SONiC takes
no run word: `800G-SONIC`, or `800G-SONIC overnight`.

## Output

- The result is saved in `Documents\RMA results` as `<rate>-<run>_<date>_<time>.xlsx`
  and opens in Excel. **Save it once in Excel before sharing**, so the formulas keep
  their results.
- Failing ports get `Fail` in red in the Summary's Pass/Fail column. Yellow cells show
  what failed. Ports with no module stay blank.
- You can overrule it: type `Fail` in any Pass/Fail cell, or delete one.

## If something goes wrong

If a run stops, nothing is saved. Fix the cause and run it again.

| Message | What to do |
| ------- | ---------- |
| `TCP connection to device failed` | Check you're on the lab network and the switch answers `ping`. |
| `Authentication to device failed` | Check the switch's entry in `SWITCHES` in `main.py`. |
| `Timed out on: <command>` | Check the switch is still reachable, then run again. |
| `Switch error on: <command>` | The switch rejected the command. Check it in the template tab. |
| `Header not found in output of: <command>` | Check the switch and modules, then run again. |
| `Expected ... line(s) per port` or `ValueError` | The switch output has changed. Don't rerun. Report it to whoever maintains the tool. |
| `usage: python main.py ...` | Give the rate and the run, such as `400G initial`. For SONiC give only `800G-SONIC` (or `800G-SONIC overnight`). |
| `FileNotFoundError: ... templates/...` | Use the `.bat` files, or run from the `RMA` folder. |

## For developers

Run the tests with `.venv\Scripts\python.exe -m pytest`. They use a fake switch and need
no lab access. `CLAUDE.md` describes the files, the design rules and the templates.
