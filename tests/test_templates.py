import re
import zipfile

import openpyxl

import checks
import excel
import templates
from fakes import PORTS_800G, port_of


def test_800g_master_tests_the_switch_ports_split_8_ways():
    workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES["800G"])
    cmds = excel.read_commands(workbook, "Result-2", "Test command!O3:O34")
    ports = []
    for i in range(len(cmds)):
        ports.append(port_of(cmds[i]))
    assert ports == PORTS_800G


def test_templates_200g_step6_expects_20_lines_per_port():
    # Step-6 formulas read every 21st row: a command line plus exactly 20 lines per port.
    step = templates.STEPS["200G"][5]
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
    ("800G", "Result-1", "B2:E289"),      # Per lane, as 800G's Summary has no BER column
    ("800G", "Result-1", "F2:J289"),
    ("800G", "Result-1", "K2:O289"),      # SNR of 20 dB or less, per lane
    ("800G", "Result-4", "B2:F600"),      # Tx and Rx 2 dB or more apart, per lane
    ("800G", "Result-5", "B5:FE400"),     # FEC bin 5 and up, in every column group
    ("400G", "Step-7 ", "D2:J700"),       # FEC bin 8 and up, across the pasted line
    ("400G", "Step-6", "P2:P33"),         # Case temperature of 70 C or more
    ("400G", "Summary", "I2:I33"),
    ("800G", "Result-2", "B2:F66"),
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
    steps = templates.STEPS[key]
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


def test_eos_ber_highlights_ignore_the_loss_of_lock_star():
    # EOS writes "1.20E-04*" after the link lost lock. Without removing the "*", VALUE fails
    # and the worst ports would stay white.
    for key, tab in (("200G", "Summary"), ("200G", "Step-4 (Pre-FEC BER)"), ("400G", "Summary"),
                     ("400G", "Step-4 "), ("800G", "Result-1")):
        assert '"*","")' in _rule_formulas(key, tab), (key, tab)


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


def test_only_the_steps_that_clear_counters_are_marked_clears():
    for key in templates.STEPS:
        workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES[key])
        steps = templates.STEPS[key]
        for i in range(len(steps)):
            cmds = excel.read_commands(workbook, steps[i].tab, steps[i].command_cells)
            clears = cmds[0].startswith("clear ")
            assert steps[i].clears == clears, key + " " + steps[i].tab


def test_limits_have_one_row_per_template():
    assert sorted(checks.LIMITS) == sorted(templates.TEMPLATE_FILES)


def test_every_check_a_template_runs_has_its_limit_set():
    # A limit that is None (no spec yet) or left out (not measured) can't be used.
    for key in templates.STEPS:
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


# Pasted lines spill across the empty columns to their right, so each of these rules
# covers them all and reads the line from its first column, as the DOM rules do.
SPILL_RULES = [("400G", "Step-7 ", "D2:J700", "$D2"), ("800G", "Result-1", "B2:E289", "$B2"),
               ("800G", "Result-1", "F2:J289", "$F2"), ("800G", "Result-1", "K2:O289", "$K2"),
               ("800G", "Result-2", "B2:F66", "$B2"), ("800G", "Result-4", "B2:F600", "$B2")]


def _formula_for(key, tab, cells):
    worksheet = openpyxl.load_workbook(templates.TEMPLATE_FILES[key])[tab]
    formula = None
    for cf in worksheet.conditional_formatting:
        if str(cf.sqref) == cells:
            formula = cf.rules[0].formula[0]
    return formula


def test_highlights_on_pasted_lines_colour_the_whole_line():
    for i in range(len(SPILL_RULES)):
        key, tab, cells, anchor = SPILL_RULES[i]
        assert anchor in _formula_for(key, tab, cells), (key, tab, cells)


def test_800g_histogram_highlight_colours_the_whole_column_group():
    # Each port's histogram fills a group of 5 columns, so every cell reads the line from
    # its group's first column.
    assert "MOD(COLUMN()" in _formula_for("800G", "Result-5", "B5:FE400")


# Summary cells that pick the value out of a step tab's pasted line, so it fits the column.
SUMMARY_VALUES = [
    ("200G", "G2", "'Step-4 (Pre-FEC BER)'!O2"), ("200G", "G33", "'Step-4 (Pre-FEC BER)'!O33"),
    ("200G", "H2", "'Step-3 (Link Status)'!O2"), ("200G", "I2", "'Step-6 (Line protocol)'!P2"),
    ("400G", "G2", "'Step-4 '!O2"), ("400G", "H2", "'Step-3'!O2"), ("400G", "I33", "'Step-6'!P33"),
    ("800G", "F2", "'Result-2'!$B$3"), ("800G", "F33", "'Result-2'!$B$65"),
]


def test_summaries_show_the_value_not_the_whole_pasted_line():
    for i in range(len(SUMMARY_VALUES)):
        key, cell, source = SUMMARY_VALUES[i]
        formula = openpyxl.load_workbook(templates.TEMPLATE_FILES[key])["Summary"][cell].value
        assert source in formula, (key, cell)
        assert formula != "=" + source, (key, cell)   # Not a plain copy of the line


def test_summary_highlights_judge_the_clean_value():
    assert 'H2<>"up"' in _formula_for("200G", "Summary", "H2:H33")
    assert 'LEFT(I2,2)<>"up"' in _formula_for("200G", "Summary", "I2:I33")
    assert 'H2<>"connected"' in _formula_for("400G", "Summary", "H2:H33")
    assert "VALUE(I2)>=70" in _formula_for("400G", "Summary", "I2:I33")
    assert "VALUE(F2)>=70" in _formula_for("800G", "Summary", "F2:F33")


# ---------- the masters are blank: nothing left over from the filled-in samples ----------

def test_masters_hold_no_old_formula_answers():
    # Excel stores each formula's last answer and may show it on open without recalculating,
    # so an old answer would look like a real result in a blank master.
    for key in templates.TEMPLATE_FILES:
        workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES[key])
        cached = openpyxl.load_workbook(templates.TEMPLATE_FILES[key], data_only=True)
        for worksheet in workbook.worksheets:
            for row in worksheet.iter_rows(max_row=700, max_col=30):
                for cell in row:
                    if isinstance(cell.value, str) and cell.value.startswith("="):
                        answer = cached[worksheet.title][cell.coordinate].value
                        assert answer is None, (key, worksheet.title, cell.coordinate, answer)


def test_masters_recalculate_when_opened():
    for key in templates.TEMPLATE_FILES:
        workbook_xml = zipfile.ZipFile(templates.TEMPLATE_FILES[key]).read("xl/workbook.xml")
        assert b'fullCalcOnLoad="1"' in workbook_xml, key


def test_400g_master_has_no_marks_left_from_its_sample():
    workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES["400G"])
    for row in range(2, 34):
        assert workbook["Summary"]["B" + str(row)].value is None, row
    for tab in ("Summary", "Step-3", "Step-4 ", "Step-5", "Step-6"):
        for row in workbook[tab].iter_rows(max_row=700, max_col=30):
            for cell in row:
                hand_coloured = (cell.fill.fill_type == "solid"
                                 and cell.fill.fgColor.rgb in ("FFFF0000", "FFFFFF00"))
                assert not hand_coloured, (tab, cell.coordinate)


def _result_tabs(workbook):
    # The Summary and the tabs the tool pastes into or reads from.
    tabs = []
    for i in range(len(workbook.sheetnames)):
        name = workbook.sheetnames[i]
        if name == "Summary" or name.startswith("Step-") or name.startswith("Result-"):
            tabs.append(name)
    return tabs


def test_arista_masters_hide_the_zeros_of_formulas_pointing_at_empty_cells():
    # Everything real on these tabs is text from the switch, so a number 0 can only come
    # from a formula reading an empty paste cell. SONiC is left alone: a real BER there
    # can be 0.
    for key in ("200G", "400G", "800G"):
        workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES[key])
        tabs = _result_tabs(workbook)
        for i in range(len(tabs)):
            assert workbook[tabs[i]].sheet_view.showZeros is False, (key, tabs[i])


def test_summary_ber_is_blank_not_0_for_an_empty_port():
    for key, source in (("200G", "'Step-4 (Pre-FEC BER)'!O2"), ("400G", "'Step-4 '!O2")):
        formula = openpyxl.load_workbook(templates.TEMPLATE_FILES[key])["Summary"]["G2"].value
        assert formula.startswith('=IF(ISNUMBER(' + source + '),"",'), key
