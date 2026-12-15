# Tests for main._run_steps. A fake switch answers each real template's commands, and each
# test checks the cells that template's formulas read.

import re

import openpyxl
import pytest
from openpyxl.utils import get_column_letter

import checks
import main
import templates
from fakes import (HISTOGRAM_LINES, PORTS_800G, PROMPT, TRANSCEIVER_OUTPUT,
                   fake_connection, fake_switch_reply, port_of)


def _fake_reply_port5_empty(cmd):
    # Like fake_switch_reply, but port 5 has no module, so its grep commands print nothing.
    reply = fake_switch_reply(cmd)
    if "grep" in cmd and port_of(cmd) == 5:
        reply = ""
    return reply


def _fake_reply_port7_extra_sn_line(cmd):
    # Like fake_switch_reply, but port 7's SN grep matches one line too many.
    reply = fake_switch_reply(cmd)
    if cmd.endswith("grep -i SN") and port_of(cmd) == 7:
        reply = reply + "\n  Another line that matches SN"
    return reply


def _ber_lane(port, lane):
    # A tiny passing rate whose digits name the port and lane, such as 1.053E-12.
    return "  Pre-FEC bit error rate      1.%02d%dE-12" % (port, lane)


def _link_lane(port, lane):
    return "  Interface state             up                      %02d-L%d" % (port, lane)


def _snr_lane(port, lane):
    # Every lane above 20 dB, and each line unique to its port and lane.
    return "   SNR   2%d.%02d dB" % (lane, port)


def _power_lane(port, line):
    # Lines 1 to 16: TX then RX for each of the 8 lanes, 0.5 dB apart.
    if line % 2 == 1:
        result = "   Optical TX power   1.%02d dBm" % port
    else:
        result = "   Optical RX power   0.%02d dBm" % port
    return result


def _lanes(make_line, port, count):
    lines = []
    for lane in range(1, count + 1):
        lines.append(make_line(port, lane))
    return "\n".join(lines)


def _fake_800g_reply(cmd):
    # Answers every command the 800G template sends. Each "EtN/1-$" command covers 8 lanes.
    port = 0
    if not cmd.startswith("clear"):
        port = port_of(cmd)
    if cmd.startswith("clear"):
        reply = ""
    elif cmd.endswith("grep -i Pre-FEC"):
        reply = _lanes(_ber_lane, port, 8)
    elif re.search(r"grep -i\s+Interface$", cmd):   # The template uses one or two spaces here.
        reply = _lanes(_link_lane, port, 8)
    elif cmd.endswith("grep -i SNR"):
        reply = _lanes(_snr_lane, port, 8)
    elif cmd.endswith("grep -i case"):
        reply = "   Case temperature   45.%02d C" % port
    elif cmd.endswith("grep -i SN"):
        # "grep -i SN" also matches the "Lane SNR(dB)" header, so it prints 2 lines.
        reply = "  Transceiver SN   SN%02d\n    Lane  SNR(dB)    VEYE(U,M,L)" % port
    elif cmd.endswith("grep -i optical"):
        reply = _lanes(_power_lane, port, 16)
    else:
        lines = [" Ethernet%d/1" % port]
        for i in range(1, HISTOGRAM_LINES):
            lines.append("  Bin%d  0" % i)
        reply = "\n".join(lines)
    return reply


def _fake_800g_reply_port5_no_module(cmd):
    # Like _fake_800g_reply, but port 5, the third port tested, has no module. As on the
    # real switch, "grep -i SN" then prints only the "Lane SNR" header, 1 line instead of 2.
    reply = _fake_800g_reply(cmd)
    if "grep" in cmd and port_of(cmd) == 5:
        if cmd.endswith("grep -i SN"):
            reply = "    Lane  SNR(dB)    VEYE(U,M,L)"
        else:
            reply = ""
    return reply


FAKE_REPLIES = {
    "200G": fake_switch_reply,
    "400G": fake_switch_reply,
    "800G": _fake_800g_reply,
}


def _fake_recording_switch(sent, reply):
    def send_command(cmd):
        sent.append(cmd)
        return reply(cmd)

    return fake_connection(send_command)


def _run_all_steps(key):
    workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES[key])
    sent = []
    connection = _fake_recording_switch(sent, FAKE_REPLIES[key])
    main._run_steps(connection, workbook, PROMPT, templates.STEPS[key])
    return workbook, sent


def _count_sent_per_step(sent, expected_starts):
    # Checks each step's commands were sent in order, from its first command and count.
    index = 0
    for i in range(len(expected_starts)):
        first_cmd, count = expected_starts[i]
        assert sent[index] == first_cmd
        index = index + count
    assert index == len(sent)


# ---------- what the run prints ----------

def test_run_steps_prints_each_command_and_its_raw_output_like_a_terminal(capsys):
    workbook, sent = _run_all_steps("400G")
    lines = capsys.readouterr().out.split("\n")
    assert lines[0] == PROMPT + sent[0]
    assert lines[1] == FAKE_REPLIES["400G"](sent[0])
    assert lines[2] == PROMPT + sent[1]


def test_run_steps_ends_each_step_with_its_count_and_seconds(capsys):
    _run_all_steps("400G")
    out = capsys.readouterr().out
    assert re.search(r"^== Step-1: 32 commands, \d+ s$", out, re.MULTILINE) is not None
    assert re.search(r"^== Step-3: 1 commands, \d+ s$", out, re.MULTILINE) is not None


def test_run_steps_does_not_print_cell_ranges(capsys):
    _run_all_steps("400G")
    assert "B3:B34" not in capsys.readouterr().out


# ---------- 200G (TH4) ----------

def test_run_steps_200g_runs_the_six_steps_in_order():
    workbook, sent = _run_all_steps("200G")
    expected_starts = [
        ("show interfaces Et1/1 phy detail | grep -i SN", 32),         # Step-1
        ("clear phy counters et1/1", 32),                               # Step-2
        ("show interfaces Et1/1 phy detail | grep -i Interface", 32),  # Step-3
        ("show interfaces Et1/1 phy detail | grep -i Pre-FEC", 32),    # Step-4
        ("show interfaces transceiver", 1),                             # Step-5
        ("sho int et 1/1", 32),                                         # Step-6
    ]
    _count_sent_per_step(sent, expected_starts)


def test_run_steps_200g_step1_sn_lands_where_column_n_reads():
    # Step-1 formulas read N2 = G3, N3 = G5, ... N33 = G65
    workbook, sent = _run_all_steps("200G")
    worksheet = workbook["Step-1 (SN)"]
    assert worksheet["G2"].value == PROMPT + "show interfaces Et1/1 phy detail | grep -i SN"
    for port in range(1, 33):
        cell = "G" + str(2 * port + 1)
        assert worksheet[cell].value == "  Transceiver SN   SN%02d" % port
    assert worksheet["G66"].value is None


def test_run_steps_200g_empty_port_keeps_later_ports_aligned():
    # Port 5 has no module. Its SN cell, G11, is blank and ports 6 to 32 stay in place.
    workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES["200G"])
    connection = fake_connection(_fake_reply_port5_empty)
    main._run_steps(connection, workbook, PROMPT, templates.STEPS["200G"])
    for tab in ("Step-1 (SN)", "Step-3 (Link Status)", "Step-4 (Pre-FEC BER)"):
        worksheet = workbook[tab]
        assert worksheet["G11"].value == " "
        assert worksheet["G13"].value.endswith("06")
        assert worksheet["G65"].value.endswith("32")
        assert worksheet["G66"].value is None


def test_run_steps_200g_extra_output_line_stops_the_run():
    workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES["200G"])
    connection = fake_connection(_fake_reply_port7_extra_sn_line)
    with pytest.raises(ValueError, match="Et7/1"):
        main._run_steps(connection, workbook, PROMPT, templates.STEPS["200G"])


def test_run_steps_200g_step2_clears_all_32_ports_and_pastes_nothing():
    workbook, sent = _run_all_steps("200G")
    clears = []
    for i in range(len(sent)):
        if sent[i].startswith("clear"):
            clears.append(sent[i])
    assert len(clears) == 32
    for port in range(1, 33):
        assert clears[port - 1] == "clear phy counters et%d/1" % port
    worksheet = workbook["Step-2 (Clear status)"]
    assert worksheet["C2"].value is None


def test_run_steps_200g_step3_link_status_lands_where_column_o_reads():
    # Step-3 formulas read O2 = G3, O3 = G5, ... O33 = G65
    workbook, sent = _run_all_steps("200G")
    worksheet = workbook["Step-3 (Link Status)"]
    for port in range(1, 33):
        cell = "G" + str(2 * port + 1)
        expected = "  Interface state             up                      %02d" % port
        assert worksheet[cell].value == expected
    assert worksheet["G66"].value is None


def test_run_steps_200g_step4_pre_fec_lands_where_column_o_reads():
    # Step-4 formulas read O2 = G3, O3 = G5, ... O33 = G65
    workbook, sent = _run_all_steps("200G")
    worksheet = workbook["Step-4 (Pre-FEC BER)"]
    for port in range(1, 33):
        cell = "G" + str(2 * port + 1)
        assert worksheet[cell].value == "  Pre-FEC bit error rate      1.0E-1%02d" % port
    assert worksheet["G66"].value is None


def test_run_steps_200g_step5_dom_starts_at_port_line_under_result_header():
    # As in the 400G sample, D4 says "Result" and the output starts at D5 with "Port".
    workbook, sent = _run_all_steps("200G")
    worksheet = workbook["Step-5 (DOM)"]
    assert worksheet["D4"].value == "Result"
    assert worksheet["D5"].value == TRANSCEIVER_OUTPUT[3]
    assert worksheet["D6"].value == TRANSCEIVER_OUTPUT[4]
    assert worksheet["D7"].value == TRANSCEIVER_OUTPUT[5]
    assert worksheet["D8"].value is None


def test_run_steps_200g_step6_line_protocol_lands_where_column_p_reads():
    # Step-6 formulas read P2 = D2, P3 = D23, ... P33 = D653. Port 1 has no command line.
    # Each later port has one plus 20 lines, so port N starts at row 2 + 21 * (N - 1).
    workbook, sent = _run_all_steps("200G")
    worksheet = workbook["Step-6 (Line protocol)"]
    for port in range(1, 33):
        row = 2 + 21 * (port - 1)
        expected = "Ethernet%d/1 is up, line protocol is up (connected)" % port
        assert worksheet["D" + str(row)].value == expected
    assert worksheet["D23"].value != worksheet["D22"].value
    assert worksheet["D22"].value.startswith(PROMPT + "sho int et 2/1")


# ---------- 400G (DX5) ----------

def test_run_steps_400g_runs_the_seven_steps_in_order():
    workbook, sent = _run_all_steps("400G")
    expected_starts = [
        ("show interfaces Et1/1 phy detail | grep -i SN", 32),                # Step-1
        ("clear phy counters et1/1", 32),                                      # Step-2
        ("sho int sta", 1),                                                    # Step-3
        ("show interfaces Et1/1 phy detail | grep -i Pre-FEC", 32),           # Step-4
        ("show interfaces transceiver", 1),                                    # Step-5
        ("show interfaces Et1/1-$ transceiver dom | grep -i case", 32),       # Step-6
        ("show int et1/1 phy diag error-correction histogram", 32),          # Step-7
    ]
    _count_sent_per_step(sent, expected_starts)


def test_run_steps_400g_step1_sn_lands_where_column_n_reads():
    # Step-1 formulas read N2 = G3, N3 = G5, ... N33 = G65
    workbook, sent = _run_all_steps("400G")
    worksheet = workbook["Step-1"]
    assert worksheet["G2"].value == PROMPT + "show interfaces Et1/1 phy detail | grep -i SN"
    for port in range(1, 33):
        cell = "G" + str(2 * port + 1)
        assert worksheet[cell].value == "  Transceiver SN   SN%02d" % port


def test_run_steps_400g_step2_clears_all_32_ports_in_order():
    workbook, sent = _run_all_steps("400G")
    clears = []
    for i in range(len(sent)):
        if sent[i].startswith("clear"):
            clears.append(sent[i])
    assert len(clears) == 32
    for port in range(1, 33):
        assert clears[port - 1] == "clear phy counters et%d/1" % port


def test_run_steps_400g_step3_link_status_one_row_per_port_where_column_o_reads():
    # Step-3 formulas read O2 = G3, O3 = G4, ... O33 = G34, from one "sho int sta" table.
    workbook, sent = _run_all_steps("400G")
    worksheet = workbook["Step-3"]
    assert worksheet["G2"].value.startswith("Port ")
    for port in range(1, 33):
        cell = "G" + str(port + 2)
        assert worksheet[cell].value.startswith("Et%d/1 " % port)
        assert worksheet[cell].value.endswith("status-%02d" % port)


def test_run_steps_400g_step4_pre_fec_lands_where_column_o_reads():
    # Step-4 formulas read O2 = G3, O3 = G5, ... O33 = G65
    workbook, sent = _run_all_steps("400G")
    worksheet = workbook["Step-4 "]
    for port in range(1, 33):
        cell = "G" + str(2 * port + 1)
        assert worksheet[cell].value == "  Pre-FEC bit error rate      1.0E-1%02d" % port


def test_run_steps_400g_step5_dom_starts_at_port_line_under_result_header():
    workbook, sent = _run_all_steps("400G")
    worksheet = workbook["Step-5"]
    assert worksheet["D4"].value == "Result"
    assert worksheet["D5"].value == TRANSCEIVER_OUTPUT[3]
    assert worksheet["D7"].value == TRANSCEIVER_OUTPUT[5]


def test_run_steps_400g_step6_case_temp_lands_where_column_p_reads():
    # Step-6 formulas read P2 = D3, P3 = D5, ... P33 = D65
    workbook, sent = _run_all_steps("400G")
    worksheet = workbook["Step-6"]
    assert worksheet["D2"].value.startswith(PROMPT + "show interfaces Et1/1-$ transceiver")
    for port in range(1, 33):
        cell = "D" + str(2 * port + 1)
        assert worksheet[cell].value == "   Case temperature   45.%02d C" % port


def test_run_steps_400g_step7_histogram_first_port_has_no_echo():
    # No formulas read this. As in the sample, port 1 starts at D2 with no command line.
    workbook, sent = _run_all_steps("400G")
    worksheet = workbook["Step-7 "]
    assert worksheet["D2"].value == " Ethernet1/1"
    second_echo = 2 + HISTOGRAM_LINES
    expected = PROMPT + "show int et2/1 phy diag error-correction histogram"
    assert worksheet["D" + str(second_echo)].value == expected
    assert worksheet["D" + str(second_echo + 1)].value == " Ethernet2/1"


def test_run_steps_400g_empty_port_keeps_later_ports_aligned():
    # Port 5 has no module. Its SN, BER and case temperature are blank. Later ports stay put.
    workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES["400G"])
    connection = fake_connection(_fake_reply_port5_empty)
    main._run_steps(connection, workbook, PROMPT, templates.STEPS["400G"])
    for tab, col in (("Step-1", "G"), ("Step-4 ", "G"), ("Step-6", "D")):
        worksheet = workbook[tab]
        assert worksheet[col + "11"].value == " "
        assert worksheet[col + "13"].value.rstrip(" C").endswith("06")   # " C" on temps
        assert worksheet[col + "65"].value.rstrip(" C").endswith("32")


# ---------- 800G (TH5) ----------

def test_run_steps_800g_runs_the_eight_checks_in_order():
    workbook, sent = _run_all_steps("800G")
    expected_starts = [
        ("clear phy counters et1/1-$", 32),                                  # Clear
        ("show interfaces Et1/1-$ phy detail | grep -i Pre-FEC", 32),        # Result-1 B
        ("show interfaces Et1/1-$ phy detail | grep -i Interface", 32),      # Result-1 F
        ("show interfaces Et1/1-$ transceiver dom | grep -i SNR", 32),       # Result-1 K
        ("show interfaces Et1/1-$ transceiver dom | grep -i case", 32),      # Result-2
        ("show interfaces Et1/1 phy detail | grep -i SN", 32),               # Result-3
        ("show interfaces Et1/1-$ transceiver dom | grep -i optical", 32),   # Result-4
        ("show int et1/1-$ phy diag error-correction histogram", 32),        # Result-5
    ]
    _count_sent_per_step(sent, expected_starts)


def test_run_steps_800g_result1_lanes_line_up_with_port_and_ch_labels():
    # Column A labels each port's block PORT-n, then CH-1 to CH-8. Each port takes 9 rows.
    workbook, sent = _run_all_steps("800G")
    worksheet = workbook["Result-1"]
    for col, make_line in (("B", _ber_lane), ("F", _link_lane), ("K", _snr_lane)):
        for k in range(32):
            port = PORTS_800G[k]
            echo_row = 2 + 9 * k
            assert worksheet[col + str(echo_row)].value.startswith(PROMPT)
            for lane in range(1, 9):
                value = worksheet[col + str(echo_row + lane)].value
                assert value == make_line(port, lane)


def test_run_steps_800g_result2_case_temp_lands_where_summary_f_reads():
    # Summary F2 = Result-2 B3, F3 = B5, ... F33 = B65
    workbook, sent = _run_all_steps("800G")
    worksheet = workbook["Result-2"]
    for k in range(32):
        cell = "B" + str(3 + 2 * k)
        assert worksheet[cell].value == "   Case temperature   45.%02d C" % PORTS_800G[k]


def test_run_steps_800g_result3_sn_lands_where_result5_row2_reads():
    # Summary C reads Result-5 row 2, which reads Result-3 B3, B6 and so on to B96.
    workbook, sent = _run_all_steps("800G")
    worksheet = workbook["Result-3"]
    for k in range(32):
        cell = "B" + str(3 + 3 * k)
        assert worksheet[cell].value == "  Transceiver SN   SN%02d" % PORTS_800G[k]
    assert worksheet["B97"].value == "    Lane  SNR(dB)    VEYE(U,M,L)"
    assert worksheet["B98"].value is None


def test_run_steps_800g_result4_tx_rx_is_16_lines_per_port():
    workbook, sent = _run_all_steps("800G")
    worksheet = workbook["Result-4"]
    for k in range(32):
        echo_row = 2 + 17 * k
        assert worksheet["B" + str(echo_row)].value.startswith(PROMPT)
        assert worksheet["B" + str(echo_row + 1)].value == _power_lane(PORTS_800G[k], 1)
        assert worksheet["B" + str(echo_row + 16)].value == _power_lane(PORTS_800G[k], 16)


def test_run_steps_800g_result5_one_histogram_per_column_group_from_row5():
    # Port k's group starts at column B + 5k. Rows 2 to 4 hold the SN formula, the PORT label
    # and the command, and must stay as they are.
    workbook, sent = _run_all_steps("800G")
    worksheet = workbook["Result-5"]
    assert worksheet["B2"].value == "='Result-3'!$B$3"
    assert worksheet["B3"].value == "PORT-1"
    for k in range(32):
        col = get_column_letter(2 + 5 * k)
        port = PORTS_800G[k]
        expected = PROMPT + "show int et%d/1-$ phy diag error-correction histogram" % port
        assert worksheet[col + "5"].value == expected
        assert worksheet[col + "6"].value == " Ethernet%d/1" % port


def test_run_steps_800g_empty_port_keeps_later_ports_aligned():
    # Port 5, the third port tested, has no module and prints only the "Lane SNR" line for
    # its SN. Its SN block becomes 2 blank rows and its lane block 8 blank rows. Every later
    # port stays where the formulas and labels expect it.
    workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES["800G"])
    connection = fake_connection(_fake_800g_reply_port5_no_module)
    main._run_steps(connection, workbook, PROMPT, templates.STEPS["800G"])
    result3 = workbook["Result-3"]
    assert result3["B9"].value == " "
    assert result3["B10"].value == " "
    assert result3["B12"].value == "  Transceiver SN   SN06"
    result1 = workbook["Result-1"]
    for lane in range(1, 9):
        assert result1["B" + str(20 + lane)].value == " "
    assert result1["B30"].value == _ber_lane(6, 1)


# ---------- Pass/Fail: _run_steps collects port output, _mark_failing_ports judges it ----------

def _fail_rows(workbook):
    rows = []
    for row in range(2, 34):
        if workbook["Summary"]["D" + str(row)].value == "Fail":
            rows.append(row)
    return rows


def _run_and_judge(key, reply):
    workbook = openpyxl.load_workbook(templates.TEMPLATE_FILES[key])
    steps = templates.STEPS[key]
    port_outputs = main._run_steps(fake_connection(reply), workbook, PROMPT, steps)
    main._mark_failing_ports(workbook, port_outputs, checks.LIMITS[key])
    return workbook


def _reply_port7_ber_too_high(cmd):
    reply = fake_switch_reply(cmd)
    if cmd.endswith("grep -i Pre-FEC") and port_of(cmd) == 7:
        reply = "  Pre-FEC bit error rate      2.50E-06"
    return reply


def _reply_port9_lane_power_apart(cmd):
    reply = fake_switch_reply(cmd)
    if cmd == "show interfaces transceiver":
        lane = "Et9/2      44.42      3.33      59.50    2.11      -0.50     0:00:05 ago"
        reply = reply + "\n" + lane
    return reply


def _reply_port4_down_and_port5_empty(cmd):
    # Port 4 has a module and its link is down. Port 5 has no module, and its link also
    # reads down, as on the real switch.
    reply = fake_switch_reply(cmd)
    down = "  Interface state             down                    3            0:11:15 ago"
    if cmd.endswith("grep -i Interface") and (port_of(cmd) == 4 or port_of(cmd) == 5):
        reply = down
    if cmd.endswith("grep -i SN") and port_of(cmd) == 5:
        reply = ""
    return reply


def _reply_port3_notconnect(cmd):
    reply = fake_switch_reply(cmd)
    if cmd == "sho int sta":
        reply = reply.replace("Et3/1             connected ", "Et3/1             notconnect")
    return reply


def _reply_800g_one_bad_lane_on_port5(cmd):
    reply = _fake_800g_reply(cmd)
    if cmd.endswith("grep -i Pre-FEC") and port_of(cmd) == 5:
        lines = reply.split("\n")
        lines[6] = "  Pre-FEC bit error rate      1.20E-06"
        reply = "\n".join(lines)
    return reply


def _reply_800g_fec_bin5_on_port6_lane3(cmd):
    reply = _fake_800g_reply(cmd)
    if cmd.endswith("histogram") and port_of(cmd) == 6:
        reply = reply + "\n Ethernet6/3\n  Bin5   1   1   0:00:05 ago"
    return reply


def test_all_ports_passing_leaves_pass_fail_blank():
    assert _fail_rows(_run_and_judge("200G", fake_switch_reply)) == []
    assert _fail_rows(_run_and_judge("400G", fake_switch_reply)) == []
    assert _fail_rows(_run_and_judge("800G", _fake_800g_reply)) == []


def test_200g_high_ber_marks_only_that_port_fail():
    assert _fail_rows(_run_and_judge("200G", _reply_port7_ber_too_high)) == [8]


def test_200g_failing_port_gets_its_note_in_the_summary():
    summary = _run_and_judge("200G", _reply_port7_ber_too_high)["Summary"]
    assert summary["E8"].value == "Pre-FEC BER 2.50E-06"
    assert summary["E9"].value is None


def test_200g_dom_lane_power_apart_marks_its_port_fail():
    assert _fail_rows(_run_and_judge("200G", _reply_port9_lane_power_apart)) == [10]


def test_200g_link_down_fails_but_a_port_without_a_module_stays_blank():
    assert _fail_rows(_run_and_judge("200G", _reply_port4_down_and_port5_empty)) == [5]


def test_400g_notconnect_marks_its_port_fail():
    assert _fail_rows(_run_and_judge("400G", _reply_port3_notconnect)) == [4]


def _reply_400g_port7_hot(cmd):
    reply = fake_switch_reply(cmd)
    if cmd.endswith("grep -i case") and port_of(cmd) == 7:
        reply = "   Case temperature   70.00 C"
    return reply


def _reply_800g_port5_hot(cmd):
    reply = _fake_800g_reply(cmd)
    if cmd.endswith("grep -i case") and port_of(cmd) == 5:
        reply = "   Case temperature   71.25 C"
    return reply


def _reply_400g_port3_bin8(cmd):
    reply = fake_switch_reply(cmd)
    if cmd.endswith("histogram") and port_of(cmd) == 3:
        reply = reply.replace("  Bin8  0", "  Bin8  4")
    return reply


def test_400g_fec_bin_8_marks_its_port_fail():
    assert _fail_rows(_run_and_judge("400G", _reply_400g_port3_bin8)) == [4]


def test_400g_case_temp_of_70_marks_its_port_fail():
    assert _fail_rows(_run_and_judge("400G", _reply_400g_port7_hot)) == [8]


def _reply_800g_port2_lane4_low_snr(cmd):
    reply = _fake_800g_reply(cmd)
    if cmd.endswith("grep -i SNR") and port_of(cmd) == 2:
        lines = reply.split("\n")
        lines[3] = "   SNR   19.50 dB"
        reply = "\n".join(lines)
    return reply


def test_800g_low_snr_on_one_lane_fails_the_port_in_test_order():
    # Port 2 is the second port tested, so it is Summary row 3.
    assert _fail_rows(_run_and_judge("800G", _reply_800g_port2_lane4_low_snr)) == [3]


def _reply_800g_port9_lane3_power_apart(cmd):
    reply = _fake_800g_reply(cmd)
    if cmd.endswith("grep -i optical") and port_of(cmd) == 9:
        lines = reply.split("\n")
        lines[5] = "   Optical RX power   -1.20 dBm"   # Lane 3's RX, 2.29 dB below its TX
        reply = "\n".join(lines)
    return reply


def test_800g_lane_power_apart_fails_the_port_in_test_order():
    # Port 9 is the fifth port tested, so it is Summary row 6.
    assert _fail_rows(_run_and_judge("800G", _reply_800g_port9_lane3_power_apart)) == [6]


def test_800g_hot_module_fails_the_port_in_test_order():
    # Port 5 is the third port tested, so it is Summary row 4.
    assert _fail_rows(_run_and_judge("800G", _reply_800g_port5_hot)) == [4]


def test_800g_fec_bin_5_on_one_lane_fails_the_port_in_test_order():
    # Port 6 is the fourth port tested, so it is Summary row 5.
    assert _fail_rows(_run_and_judge("800G", _reply_800g_fec_bin5_on_port6_lane3)) == [5]


def test_800g_one_bad_lane_fails_the_port_in_test_order():
    # Port 5 is the third port tested, so it is on Summary row 4.
    assert _fail_rows(_run_and_judge("800G", _reply_800g_one_bad_lane_on_port5)) == [4]
