import re

import openpyxl

import checks
import excel
import templates
from fakes import PORTS_800G, port_of


def test_800g_master_tests_the_switch_ports_split_8_ways():
    workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES["800G"])
    cmds = excel.get_cmds_from_excel(workbook, "Result-2", "Test command!O3:O34")
    ports = []
    for i in range(len(cmds)):
        ports.append(port_of(cmds[i]))
    assert ports == PORTS_800G


def test_templates_200g_step6_expects_20_lines_per_port():
    # Step-6 formulas read every 21st row: a command line plus exactly 20 lines per port.
    step = templates.TEMPLATES["200G"][5]
    assert step.tab == "Step-6 (Line protocol)"
    assert step.lines_per_port == 20


# The cells each master highlights yellow when a module fails its spec.
HIGHLIGHTS = [
    ("200G", "Summary", "G2:G33"),        # Pre-FEC BER of 1E-06 or worse
    ("200G", "Summary", "H2:H33"),        # Link status not up
    ("200G", "Summary", "I2:I33"),        # Line protocol not up
    ("200G", "Step-5 (DOM)", "D5:J300"),  # Tx, Rx > 2 dB apart. K has a side table.
    ("200G", "Step-3 (Link Status)", "O2:O33"),    # Each step tab's one-line-per-port column
    ("200G", "Step-4 (Pre-FEC BER)", "O2:O33"),
    ("200G", "Step-6 (Line protocol)", "P2:P33"),
    ("400G", "Step-3", "O2:O33"),
    ("400G", "Step-4 ", "O2:O33"),
    ("400G", "Summary", "G2:G33"),
    ("400G", "Summary", "H2:H33"),        # Not "connected" in "sho int sta"
    ("400G", "Step-5", "D5:J300"),
    ("800G", "Result-1", "B2:B289"),      # Per lane, as 800G's Summary has no BER column
    ("800G", "Result-1", "F2:F289"),
    ("800G", "Result-1", "K2:K289"),      # SNR of 20 dB or less, per lane
    ("800G", "Result-4", "B2:B600"),      # Tx and Rx 2 dB or more apart, per lane
    ("800G", "Result-5", "B5:FE400"),     # FEC bin 5 and up, in every column group
    ("400G", "Step-7 ", "D2:D700"),       # FEC bin 8 and up
    ("400G", "Step-6", "P2:P33"),         # Case temperature of 70 C or more
    ("400G", "Summary", "I2:I33"),
    ("800G", "Result-2", "B2:B66"),
    ("800G", "Summary", "F2:F33"),
    ("800G-SONIC", "Pre-FEC BER", "G2:G577"),   # Pasted output, 64 cages x 9 rows
    ("800G-SONIC", "Link Status", "G2:G577"),
    ("800G-SONIC", "TX RX Power", "G2:G1089"),  # Pasted output, 64 cages x 17 rows
    ("800G-SONIC", "FEC Histogram", "G2:G1217"),  # Pasted output, 64 cages x 19 rows
    ("800G-SONIC", "Temperature", "G2:G129"),     # Pasted output, 64 cages x 2 rows
    ("800G-SONIC", "Temperature", "N3:N66"),
    ("800G-SONIC", "Summary", "I2:I65"),
    ("800G-SONIC", "Pre-FEC BER", "N3:N66"),    # The per-cage tables
    ("800G-SONIC", "Link Status", "N3:N66"),
    ("800G-SONIC", "TX RX Power", "N3:N66"),
    ("800G-SONIC", "Summary", "G2:G65"),        # BER, link and power on the Summary
    ("800G-SONIC", "Summary", "H2:H65"),
    ("800G-SONIC", "Summary", "J2:J65"),
]

# Each Summary's Pass/Fail column, one row per port or cage.
PASS_FAIL_RANGES = {"200G": "D2:D33", "400G": "D2:D33", "800G": "D2:D33",
                    "800G-SONIC": "D2:D65"}


YELLOW = "FFFFFF00"
RED = "FFFF0000"


def _highlighted_ranges(worksheet, colour):
    ranges = []
    for cf in worksheet.conditional_formatting:
        for rule in cf.rules:
            if rule.dxf.fill.bgColor.rgb == colour:
                ranges.append(str(cf.sqref))
    return ranges


def test_masters_highlight_failures_in_yellow():
    for i in range(len(HIGHLIGHTS)):
        key, tab, cells = HIGHLIGHTS[i]
        workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES[key])
        assert cells in _highlighted_ranges(workbook[tab], YELLOW), (key, tab, cells)


def test_masters_highlight_a_typed_fail_in_red():
    # A person types "Fail" in the Summary's Pass/Fail column after checking a module.
    for key in templates.TEMPLATE_FILES:
        workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES[key])
        assert PASS_FAIL_RANGES[key] in _highlighted_ranges(workbook["Summary"], RED), key


def test_masters_have_no_pass_fail_typed_in():
    # A person types Pass or Fail after checking the results, so the masters start blank.
    for key in templates.TEMPLATE_FILES:
        summary = openpyxl.load_workbook(templates.TEMPLATE_FILES[key])["Summary"]
        for row in range(2, 66):
            assert summary["D" + str(row)].value is None, (key, row)
        assert summary["B2"].value is None, key


def _checks_of(key):
    found = []
    steps = templates.TEMPLATES[key]
    for i in range(len(steps)):
        if steps[i].check is not None:
            found.append(steps[i].check)
    return sorted(found)


def test_each_template_checks_the_module_and_every_spec_it_shows():
    assert _checks_of("200G") == ["ber", "dom", "link", "module", "protocol"]
    assert _checks_of("400G") == ["ber", "case_temp", "connected", "dom", "fec_bins",
                                  "module"]
    assert _checks_of("800G") == ["ber", "case_temp", "fec_bins", "lane_power", "link",
                                  "module", "snr"]
    assert _checks_of("800G-SONIC") == ["fec_bins", "lane_power", "module", "sonic_ber",
                                        "sonic_link", "sonic_temp"]


def _rule_formulas(key, tab):
    formulas = []
    worksheet = openpyxl.load_workbook(templates.TEMPLATE_FILES[key])[tab]
    for cf in worksheet.conditional_formatting:
        for rule in cf.rules:
            formulas.append(rule.formula[0])
    return " ".join(formulas)


# Which tab's yellow rules hold each limit.
LIMIT_RULES = [
    ("200G", "Summary", "ber"), ("400G", "Summary", "ber"), ("800G", "Result-1", "ber"),
    ("800G-SONIC", "Pre-FEC BER", "ber"),
    ("200G", "Step-5 (DOM)", "power_db"), ("400G", "Step-5", "power_db"),
    ("800G-SONIC", "TX RX Power", "power_db"), ("800G", "Result-4", "power_db"),
    ("200G", "Step-5 (DOM)", "temp_c"), ("400G", "Step-5", "temp_c"),
    ("400G", "Step-6", "temp_c"), ("800G", "Summary", "temp_c"),
    ("800G-SONIC", "Temperature", "temp_c"),
    ("400G", "Step-7 ", "fec_bin"), ("800G", "Result-5", "fec_bin"),
    ("800G-SONIC", "FEC Histogram", "fec_bin"),
    ("800G", "Result-1", "snr_db"),
]


def _rule_numbers(key, tab):
    # Every number a tab's rules compare against, such as the 2 in ">=2,".
    found = re.findall(r"(?:>=|<=|>)([0-9.]+(?:E[+-]?[0-9]+)?),", _rule_formulas(key, tab))
    numbers = []
    for i in range(len(found)):
        numbers.append(float(found[i]))
    return numbers


def test_yellow_highlights_use_the_same_limits_as_checks():
    # Each master's yellow rules and its rate's row in checks.LIMITS must agree, or a cell
    # could be yellow while its port passes.
    for i in range(len(LIMIT_RULES)):
        key, tab, name = LIMIT_RULES[i]
        assert checks.LIMITS[key][name] in _rule_numbers(key, tab), (key, tab, name)


def test_power_rules_fail_at_exactly_the_limit():
    # "Less than 2 dB" passes, so exactly 2 is yellow: the rule says ">=", not ">".
    for key, tab in (("200G", "Step-5 (DOM)"), ("400G", "Step-5"), ("800G-SONIC", "TX RX Power"),
                     ("800G", "Result-4")):
        formulas = _rule_formulas(key, tab)
        assert ">2," not in formulas, (key, tab)
        assert ">=2," in formulas, (key, tab)


# The limits each check reads from its rate's row in checks.LIMITS.
LIMITS_USED = {"ber": ["ber"], "sonic_ber": ["ber"], "dom": ["temp_c", "power_db"],
               "case_temp": ["temp_c"], "sonic_temp": ["temp_c"], "lane_power": ["power_db"],
               "fec_bins": ["fec_bin"], "snr": ["snr_db"], "link": [], "connected": [],
               "protocol": [],
               "sonic_link": [], "module": []}


def test_limits_have_one_row_per_template():
    assert sorted(checks.LIMITS) == sorted(templates.TEMPLATE_FILES)


def test_every_check_a_template_runs_has_its_limit_set():
    # A limit that is None (no spec yet) or left out (not measured) can't be used.
    for key in templates.TEMPLATES:
        checks_run = _checks_of(key)
        for i in range(len(checks_run)):
            needed = LIMITS_USED[checks_run[i]]
            for j in range(len(needed)):
                assert checks.LIMITS[key].get(needed[j]) is not None, (key, checks_run[i])


def test_every_summary_has_pass_fail_and_note_where_the_tool_writes():
    for key in templates.TEMPLATE_FILES:
        summary = openpyxl.load_workbook(templates.TEMPLATE_FILES[key])[templates.PASS_FAIL_TAB]
        assert summary["D1"].value == "Pass/Fail", key
        assert summary["E1"].value == "Note", key
