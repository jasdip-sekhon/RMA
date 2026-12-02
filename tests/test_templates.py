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
    ("800G-SONIC", "Pre-FEC BER", "G2:G577"),   # Pasted output, 64 cages x 9 rows
    ("800G-SONIC", "Link Status", "G2:G577"),
    ("800G-SONIC", "TX RX Power", "G2:G1089"),  # Pasted output, 64 cages x 17 rows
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
    assert _checks_of("200G") == ["ber", "link", "module", "power", "protocol"]
    assert _checks_of("400G") == ["ber", "connected", "module", "power"]
    assert _checks_of("800G") == ["ber", "link", "module"]
    assert _checks_of("800G-SONIC") == ["module", "sonic_ber", "sonic_link", "sonic_power"]


def _rule_formulas(key, tab):
    formulas = []
    worksheet = openpyxl.load_workbook(templates.TEMPLATE_FILES[key])[tab]
    for cf in worksheet.conditional_formatting:
        for rule in cf.rules:
            formulas.append(rule.formula[0])
    return " ".join(formulas)


def test_yellow_highlights_use_the_same_limits_as_checks():
    # The yellow rules in the masters and checks.py must agree, or a cell could be
    # yellow while its port passes.
    for key, tab in (("200G", "Summary"), ("400G", "Summary"), ("800G-SONIC", "Pre-FEC BER")):
        ber = _rule_formulas(key, tab)
        assert float(re.search(r">=([0-9.E+-]+),", ber).group(1)) == checks.BER_LIMIT
    for key, tab in (("200G", "Step-5 (DOM)"), ("400G", "Step-5"), ("800G-SONIC", "TX RX Power")):
        power = _rule_formulas(key, tab)
        assert float(re.search(r"\)>([0-9.]+),", power).group(1)) == checks.POWER_LIMIT_DB
