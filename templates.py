from dataclasses import dataclass
from typing import Optional

# The paths are relative to the RMA folder.
TEMPLATE_FILES = {
    "200G": "templates/TH4 Arista command for 200G 2-FR4 testing in Arista TH4_TEMPLATE -.xlsx",
    "400G": "templates/DX5 Arista command for 400G FR4 testing in Arista DX5_TEMPLATE.xlsx",
    "800G": "templates/TH5 Arista command for 800G testing in Arista TH5_TEMPLATE.xlsx",
    "800G-SONIC": "templates/SN5640 SONiC command for 800G testing_TEMPLATE.xlsx",
}


@dataclass(frozen=True)
class Step:
    tab: str                            # Where the output goes
    commands: str                       # Such as "B3:B34", or "Test command!D3:D34"
    paste: Optional[str]                # Top cell of the output, or None to paste nothing
    special: Optional[str] = None       # "skip_first_echo", "header" or "columns"
    lines_per_port: Optional[int] = 1   # Exact lines per port, or None for any length
    check: Optional[str] = None         # What checks.py judges in the output, if anything


# The tool writes "Fail" here for each failing port. Row 2 is the first port tested.
PASS_FAIL_TAB = "Summary"
PASS_FAIL_CELL = "D2"

# The steps for each template, in the order they run. The note on each row names the
# formula cells that read its output. "N2 = G3 .. G65" means N2 reads G3, N3 reads G5,
# and so on down to G65.
TEMPLATES = {
    "200G": [
        #    tab                       commands  paste special            lines check
        Step("Step-1 (SN)",            "B3:B34", "G2", None,              1,  "module"),    # N2 = G3 .. G65
        Step("Step-2 (Clear status)",  "B3:B34", None, None),                               # Clears counters
        Step("Step-3 (Link Status)",   "B3:B34", "G2", None,              1,  "link"),      # O2 = G3 .. G65
        Step("Step-4 (Pre-FEC BER)",   "B3:B34", "G2", None,              1,  "ber"),       # O2 = G3 .. G65
        Step("Step-5 (DOM)",           "A5:A5",  "D5", "header",          1,  "power"),     # No formulas
        Step("Step-6 (Line protocol)", "A2:A33", "D2", "skip_first_echo", 20, "protocol"),  # P2 = D2 .. D653
    ],
    "400G": [
        # The tab names "Step-4 " and "Step-7 " really end in a space in this master.
        #    tab        commands  paste special            lines check
        Step("Step-1",  "B3:B34", "G2", None,              1,    "module"),     # N2 = G3 .. G65
        Step("Step-2",  "B3:B34", None, None),                                  # Clears counters
        Step("Step-3",  "B2:B2",  "G2", "header",          1,    "connected"),  # O2 = G3 .. G34, one table
        Step("Step-4 ", "B3:B34", "G2", None,              1,    "ber"),        # O2 = G3 .. G65
        Step("Step-5",  "A5:A5",  "D5", "header",          1,    "power"),      # No formulas
        Step("Step-6",  "A3:A34", "D2", None),                                  # P2 = D3 .. D65
        Step("Step-7 ", "A3:A34", "D2", "skip_first_echo", None),               # No formulas, any length
    ],
    "800G": [
        # All 800G commands are in the Test command tab. Each "EtN/1-$" command covers
        # 8 lanes. Only Result-2 and Result-3 feed the Summary. Summary F reads Result-2
        # B3, B5 .. B65. Summary C reads Result-5 row 2, which reads Result-3 B3, B6 .. B96.
        # Result-4 power isn't checked yet, as no real output with modules has been seen.
        #    tab             commands               paste special    lines check
        Step("Test command", "B3:B34",              None, None),                       # Clears counters
        Step("Result-1",     "Test command!D3:D34", "B2", None,      8,    "ber"),     # Pre-FEC BER
        Step("Result-1",     "Test command!H3:H34", "F2", None,      8,    "link"),    # Link status
        Step("Result-1",     "Test command!M3:M34", "K2", None,      8),               # SNR
        Step("Result-2",     "Test command!O3:O34", "B2", None),                       # Case temperature
        Step("Result-3",     "Test command!Q3:Q34", "B2", None,      2,    "module"),  # Serial number
        Step("Result-4",     "Test command!U3:U34", "B2", None,      16),              # TX/RX power
        Step("Result-5",     "Test command!X3:X34", "B5", "columns", None),            # FEC histograms
    ],
    "800G-SONIC": [
        # NVIDIA SN5640 on SONiC. All 64 cages, each split 8 x 100G: cage N is etpN, lanes
        # Ethernet 8(N-1) to 8(N-1)+7. Every command greps its output down to a fixed line
        # count. The histogram has no grep, so it ends in "| cat" in case SONiC pages it.
        # SONiC's FEC_PRE_BER is a live rate, so there is no step that clears counters.
        # Each SONiC show command takes 0.3 to 6 s on the switch, as long for all 514
        # interfaces as for one. So the first step saves fec-stats, interfaces status and
        # the transceiver eeprom once in /tmp, and each cage greps its lines from there.
        # One measurement per tab, each named for what it holds, in the 400G Step-1 layout:
        # commands in B (formulas pointing at Test command), the pasted output in G, and a
        # per-cage table in M and N (formulas reading G). Summary C and F read the tables of
        # Serial Number and Temperature.
        #    tab              commands  paste special lines check
        Step("Test command",  "J3:J5",  None, None),                         # Saves the 3 tables
        Step("Pre-FEC BER",   "B3:B66", "G2", None,   8,    "sonic_ber"),
        Step("Link Status",   "B3:B66", "G2", None,   8,    "sonic_link"),   # The Oper column
        Step("Temperature",   "B3:B66", "G2", None),
        Step("Serial Number", "B3:B66", "G2", None,   1,    "module"),
        Step("TX RX Power",   "B3:B66", "G2", None,   16,   "sonic_power"),  # RX1-8, then TX1-8
        Step("FEC Histogram", "B3:B66", "G2", None,   None),                 # Lane 1 of each cage
    ],
}
