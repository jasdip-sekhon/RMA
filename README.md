# RMA

Runs the RMA transceiver test on an Arista or SONiC switch and fills in a copy of the
Excel template for you. For each tab, it sends the tab's commands over SSH and pastes the output
exactly where you would paste it from PuTTY, so every formula and the Summary work as
before.

## What you need

- A Windows PC with Python 3.10 or later
- Git for Windows, to get the code

## Set up on a new PC

Do this once on each PC.

1. **Install Python** from [python.org](https://www.python.org/downloads/). In the
   installer, tick **Add python.exe to PATH**.
2. **Install Git for Windows** from [git-scm.com](https://git-scm.com/download/win).
3. **Get the code.** Open PowerShell and run:

   ```powershell
   cd $HOME\Documents
   git clone https://github.com/jasdip-sekhon/RMA.git
   cd RMA
   ```

   If the repository is private, Git opens a browser window the first time and asks you
   to sign in to GitHub.
4. **Install the Python packages** into the project's own environment:

   ```powershell
   python -m venv .venv
   .venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

   This creates the `.venv` folder that the `Run ... .bat` files use. It isn't in Git,
   because it only works on the PC it was made on. Don't copy it from another PC.
5. **Check it works.** This needs no lab access:

   ```powershell
   .venv\Scripts\python.exe -m pytest
   ```

   Every test should pass.
6. **Connect to the lab network** (`Innolight-Lab`) and check the switch answers. Its
   address is in `SWITCHES` in `main.py`. Run `ping` with that address.

### Getting updates

From the `RMA` folder, run `git pull`. If `requirements.txt` changed, run the
`pip install` line from step 4 again.

## Run

In the `RMA` folder, double-click the file for the data rate you're testing:

- `Run 200G.bat`
- `Run 400G.bat`
- `Run 800G.bat` (the Arista 800G switch)
- `Run 800G SONiC.bat` (the NVIDIA SN5640 SONiC switch, all 64 cages)

For an overnight test on 800G, use `Run 800G overnight.bat` or `Run 800G SONiC
overnight.bat` instead. They run the same test, but allow FEC histogram bins 0 to 5
instead of 0 to 4 when they mark ports `Fail`. A bin 5 line still shows yellow, because
the templates highlight the normal limit, so go by the Pass/Fail column on an overnight
run.

A window opens and shows every command and what the switch sends back, as a terminal
would. A line starting `==` ends each step and says how long it took. Then you see the
number of failing ports and the file it saved. Your output and times will differ from
these:

```
7060DX4-32-F#show interfaces Et1/1 phy detail | grep -i SN
...
== Step-1 (SN): 32 commands, 9 s
...
== Step-6 (Line protocol): 32 commands, 11 s
2 port(s) failed and are marked Fail in the Summary
Saved C:\Users\<you>\Documents\RMA results\200G_20261123_164351.xlsx

Done. The result is open in Excel. Save it once before sharing.
```

When the run finishes, the result opens in Excel. The window stays open until you press
a key, so you can read what it did. A run takes a few minutes. On Arista switches it
clears the PHY counters as one of its steps, as the manual test does. The SONiC run
doesn't, because SONiC reports Pre-FEC BER as a live rate.

You can also run it from a terminal in the `RMA` folder:

```powershell
.venv\Scripts\python.exe main.py 200G
```

## Output

- Each run saves a new file in the **`RMA results`** folder inside your `Documents`
  folder, named `<rate>_<YYYYmmdd_HHMMSS>.xlsx`, or `<rate>-overnight_...` for an
  overnight run. The folder is created on the first run.
  Rename the file as you normally would, for example with the RMA and lot number.
- The templates in `templates\` are only read, never changed.
- **Save the file once in Excel before sharing.** The run opens it in Excel for you.
  Excel calculates the Summary's formulas when it opens the file, and saving keeps the
  results.
- A port with no module shows as blank in the Summary. Every other port stays on its
  own row.
- **Yellow cells are failures.** Excel highlights them as soon as the file opens:
  - Pre-FEC BER of 1E-06 or worse
  - link status or line protocol that isn't up
  - a lane whose Tx and Rx power are 2 dB or more apart
  - a module temperature of 70°C or more
  - on 800G, a lane SNR of 20 dB or less
  - any codewords in a FEC histogram bin above what's allowed. 800G and 800G SONiC
    allow bins 0 to 4 (0 to 5 on an overnight run). 400G allows bins 0 to 7.

  These show on the Summary and on each step tab's result column. On 800G and 800G
  SONiC, BER and link status are highlighted per lane: in `Result-1` on 800G, and on
  the `Pre-FEC BER` and `Link Status` tabs on 800G SONiC.
- **On 800G SONiC, the Summary shows each cage's worst BER, lanes up (`8/8 up`),
  temperature and worst Tx-Rx gap.** The `PORT Location` tab shows where each port sits
  on the switch's front panel. The commands are on each tab, and all of them are on the
  hidden `Test command` tab (right-click a tab, then Unhide).
- **On 800G SONiC, each tab also has a table on the right** (`PORT #`, one row per cage).
  It shows the value, or the cage's worst lane: the highest BER, how many lanes are up
  (`8/8 up`), or the biggest Tx-Rx gap in dB. The commands are on the left and the
  pasted output is in the middle, as on the 400G tabs.
- **The `Pass/Fail` column is filled in for you.** Each port that fails any of those
  checks gets `Fail`, in red. Ports that pass, and ports with no module, stay blank. The
  window also says how many ports failed. On the Arista 800G switch, Tx/Rx power isn't
  checked yet.
- **You can overrule it.** Type `Fail` in any Pass/Fail cell and it turns red, or delete
  a `Fail` you disagree with.

## If something goes wrong

If a run stops, nothing is saved. Fix the cause and run it again from the start.

| Message                                                | What it means                                                                                     | What to do                                                                                                                               |
| ------------------------------------------------------ | ------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| `TCP connection to device failed`                    | The switch didn't answer.                                                                         | Check you're on the lab network and the switch is up (`ping` its address).                                                             |
| `Authentication to device failed`                    | The username or password was refused.                                                             | Check the switch's entry in `SWITCHES` in `main.py`.                                                                                 |
| `Timed out on: <command>`                            | The switch took longer than 10 s to answer that command.                                          | Check the switch is still reachable, then run again.                                                                                     |
| `Switch error on: <command> -> ...`                  | The switch rejected the command. Arista starts the message with `%`, SONiC with `Usage:`, `Error:` or `-bash:`. | Check the command in the template tab named in the message.                                                                              |
| `Header not found in output of: <command>`           | A table command (DOM, `sho int sta`) returned no table.                                         | Check the switch and the modules, then run again.                                                                                        |
| `Expected 1 line(s) per port, got 2 from: <command>` | A port printed more lines than the template expects, so its results would land on the wrong rows. | Don't run it again. Report it to whoever maintains this tool, because the switch output has changed and `templates.py` needs updating. |
| `ValueError: could not convert string to float: ...` | A BER or DOM line didn't have a number where the pass/fail check expected one.                    | Don't run it again. Report it to whoever maintains this tool, because the switch output has changed and `checks.py` needs updating.    |
| `usage: python main.py 200G\|400G\|800G\|800G-SONIC, or 800G\|800G-SONIC overnight` | The data rate was missing or misspelled, or `overnight` was given for a rate without an overnight rule. | Run it again with `200G`, `400G`, `800G` or `800G-SONIC`, adding `overnight` only after `800G` or `800G-SONIC`. |
| `FileNotFoundError: ... templates/...`               | It was started from a terminal outside the `RMA` folder.                                        | Use the `Run ... .bat` files, or `cd` into the `RMA` folder first.                                                                 |

## Tests

From the `RMA` folder:

```powershell
.venv\Scripts\python.exe -m pytest
```

The tests use a fake switch and recorded output from real switches, so they need no lab
access. They take a few seconds. Run them after any change.

## Project layout

| File                                                 | Purpose                                                                      |
| ---------------------------------------------------- | ---------------------------------------------------------------------------- |
| `Run 200G.bat`, `Run 400G.bat`, `Run 800G.bat`, `Run 800G SONiC.bat`, and the two 800G `overnight` ones | Double-click launchers |
| `main.py`                                          | Entry point, with the switch details (`SWITCHES`), the results folder (`RESULTS_FOLDER`) and the run order |
| `templates.py`                                     | Each template's file and, per tab, where commands are read and output goes   |
| `excel.py`                                         | Reads commands from the workbook, shapes the output, pastes it               |
| `ssh.py`                                           | Connects to the switch and runs one command                                  |
| `checks.py`                                        | The pass/fail specs (BER and power limits), and which ports fail them        |
| `pytest.ini`                                       | Tells pytest where the tests and the code are                                |
| `requirements.txt`                                 | The Python packages, installed in setup step 4                               |
| `templates\`                                       | The blank Excel masters. A run reads them and never changes them             |
| `tests\`                                           | The tests, one file per module. `tests\data\` holds recorded sample workbooks from real switches |
| `CLAUDE.md`                                        | Design rules, paste-format rules and template details, for changing the code |
