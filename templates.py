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


# The tool writes "Fail" and a note saying why for each failing port. Row 2 is the first
# port tested.
PASS_FAIL_TAB = "Summary"
PASS_FAIL_CELL = "D2"
NOTE_CELL = "E2"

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
        Step("Step-5 (DOM)",           "A5:A5",  "D5", "header",          1,  "dom"),       # No formulas
        Step("Step-6 (Line protocol)", "A2:A33", "D2", "skip_first_echo", 20, "protocol"),  # P2 = D2 .. D653
    ],
    "400G": [
        #    tab        commands  paste special            lines check
        Step("Step-1",  "B3:B34", "G2", None,              1,    "module"),     # N2 = G3 .. G65
        Step("Step-2",  "B3:B34", None, None),                                  # Clears counters
        Step("Step-3",  "B2:B2",  "G2", "header",          1,    "connected"),  # O2 = G3 .. G34, one table
        Step("Step-4 ", "B3:B34", "G2", None,              1,    "ber"),        # O2 = G3 .. G65
        Step("Step-5",  "A5:A5",  "D5", "header",          1,    "dom"),        # No formulas
        Step("Step-6",  "A3:A34", "D2", None,              1,    "case_temp"),  # P2 = D3 .. D65
        Step("Step-7 ", "A3:A34", "D2", "skip_first_echo", None, "fec_bins"),   # No formulas, any length
    ],
    "800G": [
        #    tab             commands               paste special    lines check
        Step("Test command", "B3:B34",              None, None),                       # Clears counters
        Step("Result-1",     "Test command!D3:D34", "B2", None,      8,    "ber"),     # Pre-FEC BER
        Step("Result-1",     "Test command!H3:H34", "F2", None,      8,    "link"),    # Link status
        Step("Result-1",     "Test command!M3:M34", "K2", None,      8,    "snr"),     # SNR
        Step("Result-2",     "Test command!O3:O34", "B2", None,      1,    "case_temp"),  # Case temperature
        Step("Result-3",     "Test command!Q3:Q34", "B2", None,      2,    "module"),  # Serial number
        Step("Result-4",     "Test command!U3:U34", "B2", None,      16,   "lane_power"),  # TX/RX power
        Step("Result-5",     "Test command!X3:X34", "B5", "columns", None, "fec_bins"),  # FEC histograms
    ],
    "800G-SONIC": [
        #    tab              commands  paste special lines check
        Step("Test command",  "J3:J5",  None, None),                         # Saves the 3 tables
        Step("Pre-FEC BER",   "B3:B66", "G2", None,   8,    "sonic_ber"),
        Step("Link Status",   "B3:B66", "G2", None,   8,    "sonic_link"),   # The Oper column
        Step("Temperature",   "B3:B66", "G2", None,   1,    "sonic_temp"),
        Step("Serial Number", "B3:B66", "G2", None,   1,    "module"),
        Step("TX RX Power",   "B3:B66", "G2", None,   16,   "lane_power"),   # RX1-8, then TX1-8
        Step("FEC Histogram", "B3:B66", "G2", None,   None, "fec_bins"),     # Lane 1 of each cage
    ],
}
