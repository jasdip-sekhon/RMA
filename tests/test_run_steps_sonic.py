# Tests for main._run_steps on the 800G SONiC template (NVIDIA SN5640, 64 cages of 8 lanes).
# The fake switch answers in the formats recorded from the real box on 2026-11-30.

import re

import openpyxl

import checks
import main
import templates
from fakes import fake_connection

PROMPT = "admin@sonic:~$"
LETTERS = "abcdefgh"


def _cage_of(cmd):
    # Cage N is etpN, and its lanes are Ethernet 8(N-1) to 8(N-1)+7.
    match = re.search(r"etp(\d+)", cmd)
    if match is not None:
        cage = int(match.group(1))
    else:
        cage = int(re.search(r"Ethernet\(?(\d+)", cmd).group(1)) // 8 + 1
    return cage


def _fec_line(cage, lane, ber):
    return ("  Ethernet%d        U     468,259             0           468,277       %s"
            "               0           9.41e-10" % (8 * (cage - 1) + lane - 1, ber))


def _status_line(cage, lane, oper):
    number = 8 * (cage - 1) + lane - 1
    return (" Ethernet%d       %d     100G   9100    N/A    etp%d%s  routed      %s       up"
            "  OSFP 8X Pluggable Transceiver         N/A"
            % (number, number, cage, LETTERS[lane - 1], oper))


def _ber(cage, lane):
    # A tiny passing rate whose digits name the cage and lane, such as 1.053e-12.
    return "1.%02d%de-12" % (cage, lane)


def _power_lines(cage, tx, rx):
    lines = []
    for lane in range(1, 9):
        lines.append("                RX%dPower: %sdBm" % (lane, rx[lane - 1]))
    for lane in range(1, 9):
        lines.append("                TX%dPower: %sdBm" % (lane, tx[lane - 1]))
    return lines


def _histogram(cage, bad_bin=None):
    # Clean codewords in BIN0, none above, unless bad_bin has one.
    lines = ["Symbol Errors Per Codeword       Codewords",
             "----------------------------  ------------"]
    for i in range(16):
        count = 0
        if i == 0:
            count = cage
        elif i == bad_bin:
            count = 1
        else:
            pass   # A clean bin.
        lines.append("BIN%d                          %d" % (i, count))
    return lines


def _fake_sonic_reply(cmd):
    if " > /tmp/" in cmd:
        return ""   # Saving a table to a file prints nothing.
    cage = _cage_of(cmd)
    if "rma_fec" in cmd:
        lines = []
        for lane in range(1, 9):
            lines.append(_fec_line(cage, lane, _ber(cage, lane)))
    elif "rma_status" in cmd:
        lines = []
        for lane in range(1, 9):
            lines.append(_status_line(cage, lane, "up"))
    elif "Temperature:" in cmd:
        lines = ["                Temperature: 53.%02dC" % cage]
    elif "Vendor SN" in cmd:
        lines = ["        Vendor SN: SN%02d" % cage]
    elif "Power" in cmd:
        lines = _power_lines(cage, ["1.5"] * 8, ["1.4"] * 8)
    else:
        lines = _histogram(cage)
    return "\n".join(lines)


def _reply_cage3_empty(cmd):
    # As on the real box, an empty cage still lists its lanes (down, BER 0), but the
    # transceiver greps print nothing.
    reply = _fake_sonic_reply(cmd)
    if " > /tmp/" not in cmd and _cage_of(cmd) == 3:
        if "rma_fec" in cmd:
            lines = []
            for lane in range(1, 9):
                lines.append(_fec_line(3, lane, "0"))
            reply = "\n".join(lines)
        elif "rma_status" in cmd:
            lines = []
            for lane in range(1, 9):
                lines.append(_status_line(3, lane, "down"))
            reply = "\n".join(lines)
        elif "grep" in cmd:
            reply = ""
    return reply


def _reply_four_failures(cmd):
    # Cage 10 lane 4 has a high BER, cage 20 lane 2's Tx and Rx are 3 dB apart, cage 40
    # lane 8 is down with a module in, and cage 50 has a codeword in FEC bin 5.
    reply = _fake_sonic_reply(cmd)
    cage = 0
    if " > /tmp/" not in cmd:
        cage = _cage_of(cmd)
    if "rma_fec" in cmd and cage == 10:
        reply = reply.replace(_ber(10, 4), "2.0e-06")
    elif "Power" in cmd and cage == 20:
        rx = ["1.4"] * 8
        rx[1] = "-1.5"
        reply = "\n".join(_power_lines(20, ["1.5"] * 8, rx))
    elif "rma_status" in cmd and cage == 40:
        reply = reply.replace(_status_line(40, 8, "up"), _status_line(40, 8, "down"))
    elif "fec-histogram" in cmd and cage == 50:
        reply = "\n".join(_histogram(50, 5))
    return reply


def _run(reply):
    workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES["800G-SONIC"])
    sent = []

    def send_command(cmd):
        sent.append(cmd)
        return reply(cmd)

    steps = templates.STEPS["800G-SONIC"]
    port_outputs = main._run_steps(fake_connection(send_command), workbook, PROMPT, steps)
    return workbook, sent, port_outputs


def _fail_rows(workbook):
    rows = []
    for row in range(2, 66):
        if workbook["Summary"]["D" + str(row)].value == "Fail":
            rows.append(row)
    return rows


# ---------- commands ----------

def test_sonic_saves_the_three_slow_tables_once_before_the_cages():
    # Each SONiC show command takes 0.3 to 6 s on the switch, for one port or all of
    # them. Run once and saved, each cage then greps its lines from the file in 0.09 s.
    workbook, sent, port_outputs = _run(_fake_sonic_reply)
    assert sent[0] == "show interfaces counters fec-stats > /tmp/rma_fec.txt"
    assert sent[1] == "show interfaces status > /tmp/rma_status.txt"
    assert sent[2] == "show interfaces transceiver eeprom --dom > /tmp/rma_eeprom.txt"


def test_sonic_runs_six_commands_on_each_of_64_cages_in_order():
    workbook, sent, port_outputs = _run(_fake_sonic_reply)
    assert len(sent) == 3 + 6 * 64
    firsts = [sent[3], sent[67], sent[131], sent[195], sent[259], sent[323]]
    assert firsts == [
        'grep -wE "Ethernet(0|1|2|3|4|5|6|7)" /tmp/rma_fec.txt',
        'grep -E " etp1[a-h] " /tmp/rma_status.txt',
        "sed -n '/^Ethernet0: /,/^Ethernet1: /p' /tmp/rma_eeprom.txt | grep \"Temperature:\"",
        "sed -n '/^Ethernet0: /,/^Ethernet1: /p' /tmp/rma_eeprom.txt | grep \"Vendor SN\"",
        "sed -n '/^Ethernet0: /,/^Ethernet1: /p' /tmp/rma_eeprom.txt"
        " | grep -E \"[RT]X[0-9]Power\"",
        "show interfaces counters fec-histogram Ethernet0 | cat",
    ]
    assert sent[66] == 'grep -wE "Ethernet(504|505|506|507|508|509|510|511)" /tmp/rma_fec.txt'
    assert sent[194] == ("sed -n '/^Ethernet504: /,/^Ethernet505: /p' /tmp/rma_eeprom.txt"
                         " | grep \"Temperature:\"")


# ---------- commands on each tab, and all of them in Test command ----------

def test_each_result_tab_shows_its_commands_from_the_test_command_tab():
    # As in the 200G and 400G templates, a person working by hand can copy each command
    # from the tab they paste into. Test command holds the one real copy.
    workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES["800G-SONIC"])
    sources = [("Pre-FEC BER", "C"), ("Link Status", "D"), ("Temperature", "E"),
               ("Serial Number", "F"), ("TX RX Power", "G"), ("FEC Histogram", "H")]
    for i in range(len(sources)):
        tab, source = sources[i]
        for row in range(3, 67):
            cell = workbook[tab]["B" + str(row)].value
            assert cell == "='Test command'!%s%d" % (source, row), (tab, row)


# ---------- PORT Location and the hidden commands tab ----------

def test_test_command_tab_is_hidden_like_meta_rma_cmd():
    workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES["800G-SONIC"])
    assert workbook["Test command"].sheet_state == "hidden"


def test_ber_and_link_tables_are_blank_for_a_cage_with_no_serial_number():
    # An empty cage still lists its lanes (BER 0, down), but has no module to judge,
    # as checks.py's "module" rule says. Summary G and H read these cells.
    workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES["800G-SONIC"])
    for tab in ["Pre-FEC BER", "Link Status"]:
        assert workbook[tab]["N3"].value.startswith("=IF('Serial Number'!N3=\"\",\"\",")
        assert workbook[tab]["N66"].value.startswith("=IF('Serial Number'!N66=\"\",\"\",")


def test_down_link_lines_of_an_empty_cage_are_not_yellow():
    workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES["800G-SONIC"])
    rules = workbook["Link Status"].conditional_formatting
    found = False
    for cf in rules:
        if str(cf.sqref).startswith("G2"):
            formula = cf.rules[0].formula[0]
            found = "INDEX('Serial Number'!$N$3:$N$66,INT((ROW()-2)/9)+1)<>\"\"" in formula
    assert found


def test_measurement_tabs_fit_on_screen_with_narrow_gaps_and_85_percent_zoom():
    workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES["800G-SONIC"])
    tabs = ["Pre-FEC BER", "Link Status", "Temperature", "Serial Number", "TX RX Power",
            "FEC Histogram"]
    gaps = ["A", "C", "D", "E", "F", "H", "I", "J", "K", "L"]
    for i in range(len(tabs)):
        worksheet = workbook[tabs[i]]
        assert worksheet.sheet_view.zoomScale == 85
        for j in range(len(gaps)):
            assert worksheet.column_dimensions[gaps[j]].width <= 2


def test_port_location_comes_first_and_draws_4_rows_numbered_down_each_column():
    # As on the switch's front panel and the Arista TH5 tab: 1 to 4 down the first
    # column, 5 to 8 down the next, and so on to 61 to 64.
    workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES["800G-SONIC"])
    assert workbook.sheetnames[0] == "PORT Location"
    ws = workbook["PORT Location"]
    assert ws["B3"].value == "Port 1"
    assert ws["B6"].value == "Port 4"
    assert ws["C3"].value == "Port 5"
    assert ws["Q6"].value == "Port 64"


def test_port_location_holds_only_the_port_grid():
    ws = openpyxl.load_workbook(templates.TEMPLATE_FILES["800G-SONIC"])["PORT Location"]
    assert ws.max_row == 6


# ---------- layout: command in B, pasted output in G, per-cage table in M and N ----------
# This is the 400G Step-1 layout. Cage k's command and table row are on row k + 3.

def _formula(workbook, tab, cell):
    return workbook[tab][cell].value


def test_each_measurement_tab_lists_the_64_cages_in_its_table():
    workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES["800G-SONIC"])
    for tab in ("Pre-FEC BER", "Link Status", "Temperature", "Serial Number", "TX RX Power"):
        assert workbook[tab]["M3"].value == "Port-1"
        assert workbook[tab]["M66"].value == "Port-64"


def test_one_value_tables_read_each_cages_line_of_pasted_output():
    # Cage k's single line is on row 3 + 2(k - 1): G3 for cage 1, G129 for cage 64.
    workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES["800G-SONIC"])
    for tab in ("Temperature", "Serial Number"):
        assert "G3," in _formula(workbook, tab, "N3")
        assert "G129," in _formula(workbook, tab, "N66")


def test_lane_tables_read_all_8_lanes_of_each_cage():
    # Cage k lane n is on row 3 + 9(k - 1) + (n - 1): G3 to G10 for cage 1, and up to G577
    # for cage 64. Power reads RX lane n and TX lane n, 8 rows apart.
    workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES["800G-SONIC"])
    for tab in ("Pre-FEC BER", "Link Status"):
        assert "(G3)" in _formula(workbook, tab, "N3")
        assert "(G10)" in _formula(workbook, tab, "N3")
        assert "(G577)" in _formula(workbook, tab, "N66")
    assert "G3," in _formula(workbook, "TX RX Power", "N3")
    assert "G18," in _formula(workbook, "TX RX Power", "N3")
    assert "G1089," in _formula(workbook, "TX RX Power", "N66")


def _check_lanes(worksheet, make_line):
    # Each cage takes 9 rows of pasted output: its command line, then one line per lane.
    for k in range(64):
        cage = k + 1
        echo_row = 2 + 9 * k
        assert worksheet["G" + str(echo_row)].value.startswith(PROMPT)
        for lane in range(1, 9):
            assert worksheet["G" + str(echo_row + lane)].value == make_line(cage, lane)


def _fec_line_passing(cage, lane):
    return _fec_line(cage, lane, _ber(cage, lane))


def _status_line_up(cage, lane):
    return _status_line(cage, lane, "up")


def test_sonic_ber_lanes_are_pasted_9_rows_per_cage():
    workbook, sent, port_outputs = _run(_fake_sonic_reply)
    _check_lanes(workbook["Pre-FEC BER"], _fec_line_passing)


def test_sonic_link_lanes_are_pasted_9_rows_per_cage():
    workbook, sent, port_outputs = _run(_fake_sonic_reply)
    _check_lanes(workbook["Link Status"], _status_line_up)


def test_sonic_sn_and_temperature_land_where_the_summary_reads():
    workbook, sent, port_outputs = _run(_fake_sonic_reply)
    summary = workbook["Summary"]
    for k in range(64):
        row = 3 + 2 * k
        temperature = workbook["Temperature"]["G" + str(row)].value
        sn = workbook["Serial Number"]["G" + str(row)].value
        assert temperature.strip() == "Temperature: 53.%02dC" % (k + 1)
        assert sn.strip() == "Vendor SN: SN%02d" % (k + 1)
        # The Summary reads the clean value from each tab's table (row k + 3).
        assert summary["C" + str(k + 2)].value == "='Serial Number'!N%d" % (k + 3)
        assert summary["I" + str(k + 2)].value == "='Temperature'!N%d" % (k + 3)


def test_sonic_summary_has_the_400g_columns_plus_power():
    # A No., B RMA #, C SN, D Pass/Fail, E Note, F Port #, G Pre-FEC BER, H Link Status,
    # I Temp, as on 400G, and J the worst Tx-Rx gap, as power is a SONiC check.
    summary = openpyxl.load_workbook(templates.TEMPLATE_FILES["800G-SONIC"])["Summary"]
    heads = []
    for col in "ABCDEFGHIJ":
        heads.append(summary[col + "1"].value)
    assert heads == ["No.", "RMA #", "SN", "Pass/Fail", "Note", "Port #", "Pre-FEC BER",
                     "Link Status", "Temp", "Worst |Tx - Rx| (dB)"]
    assert summary["F7"].value == "Port-6"
    assert summary["G7"].value == "='Pre-FEC BER'!N8"
    assert summary["H7"].value == "='Link Status'!N8"
    assert summary["J7"].value == "='TX RX Power'!N8"


def test_sonic_power_is_rx_then_tx_16_lines_per_cage():
    workbook, sent, port_outputs = _run(_fake_sonic_reply)
    worksheet = workbook["TX RX Power"]
    for k in range(64):
        echo_row = 2 + 17 * k
        assert worksheet["G" + str(echo_row)].value.startswith(PROMPT)
        assert worksheet["G" + str(echo_row + 1)].value.strip() == "RX1Power: 1.4dBm"
        assert worksheet["G" + str(echo_row + 16)].value.strip() == "TX8Power: 1.5dBm"


def test_sonic_histogram_is_stacked_one_cage_after_another():
    workbook, sent, port_outputs = _run(_fake_sonic_reply)
    worksheet = workbook["FEC Histogram"]
    command = "show interfaces counters fec-histogram Ethernet%d | cat"
    assert worksheet["G2"].value == PROMPT + command % 0
    assert worksheet["G21"].value == PROMPT + command % 8


def test_sonic_empty_cage_keeps_later_cages_aligned():
    workbook, sent, port_outputs = _run(_reply_cage3_empty)
    assert workbook["Serial Number"]["G7"].value == " "
    assert workbook["Serial Number"]["G9"].value == "        Vendor SN: SN04"
    power = workbook["TX RX Power"]
    for i in range(1, 17):
        assert power["G" + str(36 + i)].value == " "
    assert power["G" + str(54)].value.strip() == "RX1Power: 1.4dBm"


# ---------- Pass/Fail ----------

def test_sonic_all_cages_passing_leaves_pass_fail_blank():
    workbook, sent, port_outputs = _run(_fake_sonic_reply)
    main._mark_failing_ports(workbook, port_outputs, checks.LIMITS["800G-SONIC"])
    assert _fail_rows(workbook) == []


def test_sonic_ber_power_link_and_fec_bin_failures_mark_their_cages():
    workbook, sent, port_outputs = _run(_reply_four_failures)
    main._mark_failing_ports(workbook, port_outputs, checks.LIMITS["800G-SONIC"])
    assert _fail_rows(workbook) == [11, 21, 41, 51]
    summary = workbook["Summary"]
    notes = [summary["E11"].value, summary["E21"].value, summary["E41"].value,
             summary["E51"].value]
    assert notes == ["Pre-FEC BER 2.00E-06", "Tx/Rx 3.00 dB", "Link down", "FEC bin 5"]


def test_sonic_fec_bin_4_passes():
    def reply(cmd):
        result = _fake_sonic_reply(cmd)
        if "fec-histogram" in cmd and _cage_of(cmd) == 50:
            result = "\n".join(_histogram(50, 4))
        return result

    workbook, sent, port_outputs = _run(reply)
    main._mark_failing_ports(workbook, port_outputs, checks.LIMITS["800G-SONIC"])
    assert _fail_rows(workbook) == []


def test_sonic_hot_module_marks_its_cage_fail():
    def reply(cmd):
        result = _fake_sonic_reply(cmd)
        if "Temperature:" in cmd and _cage_of(cmd) == 30:
            result = "                Temperature: 70.5C"
        return result

    workbook, sent, port_outputs = _run(reply)
    main._mark_failing_ports(workbook, port_outputs, checks.LIMITS["800G-SONIC"])
    assert _fail_rows(workbook) == [31]


def test_sonic_empty_cage_is_not_failed_although_its_lanes_are_down():
    workbook, sent, port_outputs = _run(_reply_cage3_empty)
    main._mark_failing_ports(workbook, port_outputs, checks.LIMITS["800G-SONIC"])
    assert _fail_rows(workbook) == []
