import pytest

import checks
from checks import PortOutput

# The limits these tests judge against. They are the user's specs, as the last test checks.
SPEC = {"ber": 1e-6, "power_db": 2.0, "temp_c": 70.0, "fec_bin": 5, "snr_db": 20.0}


def _fails_with(check, line, limits):
    return len(checks._line_failures(check, line, limits)) > 0


def _fails(check, line):
    return _fails_with(check, line, SPEC)


def _failing(outputs):
    return checks.failing_ports(outputs, SPEC)[0]


def _notes(outputs):
    return checks.failing_ports(outputs, SPEC)[1]


# ---------- _fails: one line against one spec ----------

def test_ber_of_xe_07_passes():
    assert _fails("ber", "  Pre-FEC bit error rate      9.99E-07") is False


def test_ber_of_1e_06_fails():
    assert _fails("ber", "  Pre-FEC bit error rate      1.00E-06") is True


def test_ber_below_the_switch_floor_passes():
    # EOS writes "< 6.35E-12" when the rate is too low to measure.
    assert _fails("ber", "  Pre-FEC bit error rate      < 6.35E-12") is False


def test_ber_with_the_loss_of_lock_star_is_judged_by_its_number():
    # EOS adds "*" to a reading taken after the link lost lock, as seen on the 800G switch.
    assert _fails("ber", "  Pre-FEC bit error rate      1.20E-04*") is True
    assert _fails("ber", "  Pre-FEC bit error rate      9.99E-07*") is False


def test_ber_line_with_no_number_stops_the_run():
    with pytest.raises(ValueError):
        _fails("ber", "  Pre-FEC bit error rate      n/a")


def test_link_up_passes_and_down_fails():
    up = "  Interface state             up                      4            0:11:01 ago"
    down = "  Interface state             down                    3            0:11:15 ago"
    assert _fails("link", up) is False
    assert _fails("link", down) is True


def test_line_protocol_up_passes_and_down_or_notpresent_fails():
    up = "Ethernet2/1 is up, line protocol is up (connected)"
    down = "Ethernet5/1 is down, line protocol is down (notconnect)"
    notpresent = "Ethernet32/1 is down, line protocol is notpresent"
    assert _fails("protocol", up) is False
    assert _fails("protocol", down) is True
    assert _fails("protocol", notpresent) is True


def test_line_protocol_ignores_the_other_sho_int_lines():
    assert _fails("protocol", "  Hardware is Ethernet, address is 001c.7300.0001") is False


def test_connected_passes_and_notconnect_fails():
    ok = "Et1/1             connected    100      full   400G   400GBASE-FR4"
    bad = "Et2/1             notconnect   101      full   400G   400GBASE-FR4"
    assert _fails("connected", ok) is False
    assert _fails("connected", bad) is True


def test_power_less_than_2_db_apart_passes():
    assert _fails("dom", "Et2/2  44.42  3.33  56.00  1.99  0.00  0:00:05 ago") is False


def test_power_2_db_or_more_apart_fails():
    assert _fails("dom", "Et2/2  44.42  3.33  56.00  2.00  0.00  0:00:05 ago") is True
    assert _fails("dom", "Et2/1  44.42  3.33  59.50  2.11  -0.50  0:00:05 ago") is True


# ---------- failing_ports: which ports fail ----------

def test_a_failing_line_fails_its_port():
    outputs = [
        PortOutput("ber", 1, ["  Pre-FEC bit error rate      1.0E-11"], 1),
        PortOutput("ber", 2, ["  Pre-FEC bit error rate      2.5E-06"], 1),
    ]
    assert _failing(outputs) == [2]


def test_one_failing_lane_fails_the_whole_port():
    lanes = []
    for lane in range(8):
        lanes.append("  Pre-FEC bit error rate      1.0E-11")
    lanes[3] = "  Pre-FEC bit error rate      3.0E-06"
    assert _failing([PortOutput("ber", 4, lanes, 8)]) == [4]


def test_table_lines_fail_the_port_they_name():
    # One "show interfaces transceiver" command lists every port's lanes.
    table = [
        "Port      (Celsius)  (Volts)   (mA)      (dBm)     (dBm)     Last Update",
        "-----     ---------  --------  --------  --------  --------  ------------",
        "Et1/1      46.12      3.33      60.00    0.87      -0.91     0:00:05 ago",
        "Et7/3      44.42      3.33      59.50    2.11      -0.50     0:00:05 ago",
    ]
    assert _failing([PortOutput("dom", 1, table, 1)]) == [7]


def test_a_port_without_a_module_is_never_failed():
    # With no module, the SN grep prints nothing, but the link still reads "down".
    down = "  Interface state             down                    1            1:27:19 ago"
    outputs = [
        PortOutput("module", 32, [], 1),
        PortOutput("link", 32, [down], 1),
    ]
    assert _failing(outputs) == []


def test_each_failing_port_is_listed_once_in_order():
    down = "  Interface state             down                    3            0:11:15 ago"
    outputs = [
        PortOutput("link", 9, [down], 1),
        PortOutput("ber", 3, ["  Pre-FEC bit error rate      2.0E-06"], 1),
        PortOutput("ber", 9, ["  Pre-FEC bit error rate      2.0E-06"], 1),
    ]
    assert _failing(outputs) == [3, 9]


# ---------- SONiC lines (NVIDIA SN5640, SONiC 202412) ----------

FEC_LINE = (" Ethernet32        U     468,259             0           468,277       %s"
            "               0           9.41e-10")
STATUS_LINE = (" Ethernet32       32     100G   9100    N/A    etp5a  routed      %s       up"
               "  OSFP 8X Pluggable Transceiver         N/A")


def test_sonic_ber_reads_the_fec_pre_ber_column():
    assert _fails("sonic_ber", FEC_LINE % "3.01e-10") is False
    assert _fails("sonic_ber", FEC_LINE % "1.2e-06") is True


def test_sonic_link_reads_the_oper_column():
    assert _fails("sonic_link", STATUS_LINE % "up") is False
    assert _fails("sonic_link", STATUS_LINE % "down") is True


def _dom_lines(tx, rx):
    # What "eeprom --dom | grep -E '[RT]X[0-9]Power'" prints: RX1..RX8, then TX1..TX8.
    lines = []
    for lane in range(1, 9):
        lines.append("                RX%dPower: %sdBm" % (lane, rx[lane - 1]))
    for lane in range(1, 9):
        lines.append("                TX%dPower: %sdBm" % (lane, tx[lane - 1]))
    return lines


def test_sonic_lane_power_within_2_db_on_every_lane_passes():
    lines = _dom_lines(["1.517"] * 8, ["1.471"] * 8)
    assert _failing([PortOutput("lane_power", 5, lines, 16)]) == []


def test_sonic_lane_power_pairs_each_lanes_tx_with_its_own_rx():
    tx = ["1.5"] * 8
    rx = ["1.4"] * 8
    rx[2] = "-0.8"   # Lane 3 is 2.3 dB apart.
    lines = _dom_lines(tx, rx)
    assert _failing([PortOutput("lane_power", 5, lines, 16)]) == [5]


def test_sonic_lane_power_exactly_2_db_apart_fails():
    tx = ["1.5"] * 8
    rx = ["1.5"] * 8
    rx[7] = "-0.5"   # Lane 8 is exactly 2 dB apart.
    assert _failing([PortOutput("lane_power", 5, _dom_lines(tx, rx), 16)]) == [5]


# ---------- fec_bins: 800G FEC histogram, bin 5 and up must be 0 ----------

def test_fec_bins_count_in_bin_4_passes():
    assert _fails("fec_bins", "  Bin4   12   3   0:00:05 ago") is False


def test_fec_bins_one_codeword_in_bin_5_fails():
    assert _fails("fec_bins", "  Bin5   1   1   0:00:05 ago") is True


def test_fec_bins_zero_in_high_bins_passes():
    assert _fails("fec_bins", "  Bin15   0   0   never") is False


def test_fec_bins_reads_the_16_plus_bin():
    assert _fails("fec_bins", "  Bin16+   7   1   0:00:05 ago") is True


def test_fec_bins_reads_sonic_upper_case_bins():
    assert _fails("fec_bins", "BIN5   2") is True
    assert _fails("fec_bins", "BIN4   2") is False


def test_fec_bins_ignores_header_and_port_lines():
    assert _fails("fec_bins", "  Symbol Errors Per Codeword   Codewords   Changes") is False
    assert _fails("fec_bins", " Ethernet2/1") is False
    assert _fails("fec_bins", " BCM78900-PEREGRINE line (phy 0)") is False


# ---------- temperature: below 70 C passes, 70 C or more fails ----------

def test_case_temp_below_70_passes():
    assert _fails("case_temp", "   Case temperature   69.99 C") is False


def test_case_temp_of_70_or_more_fails():
    assert _fails("case_temp", "   Case temperature   70.00 C") is True


def test_sonic_temp_reads_the_number_after_the_colon():
    assert _fails("sonic_temp", "                Temperature: 53.117C") is False
    assert _fails("sonic_temp", "                Temperature: 71.5C") is True


def test_dom_line_fails_on_temperature_as_well_as_power():
    hot = "Et2/1      70.20      3.30      80.00    2.11      1.04      0:00:01 ago"
    cool = "Et2/1      54.83      3.30      80.00    2.11      1.04      0:00:01 ago"
    assert _fails("dom", hot) is True
    assert _fails("dom", cool) is False


# ---------- LIMITS: each data rate's specs ----------

def test_limits_are_the_users_specs():
    # A limit a rate doesn't measure at all is left out.
    assert checks.LIMITS["200G"] == {"ber": 1e-6, "power_db": 2.0, "temp_c": 70.0}
    assert checks.LIMITS["400G"] == {"ber": 1e-6, "power_db": 2.0, "temp_c": 70.0,
                                     "fec_bin": 8}
    assert checks.LIMITS["800G"] == {"ber": 1e-6, "power_db": 2.0, "temp_c": 70.0,
                                     "fec_bin": 5, "snr_db": 20.0}
    assert checks.LIMITS["800G-SONIC"] == {"ber": 1e-6, "power_db": 2.0, "temp_c": 70.0,
                                           "fec_bin": 5}


# ---------- snr: above 20 dB passes ----------

def test_snr_above_20_db_passes():
    assert _fails("snr", "   SNR                                      20.01 dB") is False


def test_snr_of_20_db_or_less_fails():
    assert _fails("snr", "   SNR                                      20.00 dB") is True
    assert _fails("snr", "   SNR                                      19.50 dB") is True


# ---------- 400G FEC: bins 0 to 7 allowed, so bin 8 and up fail ----------

def test_400g_fec_allows_its_bin0_7_line_and_fails_bin_8():
    limits = checks.LIMITS["400G"]
    assert _fails_with("fec_bins", "  Bin0-7   99006578856   245   0:00:00 ago", limits) is False
    assert _fails_with("fec_bins", "  Bin8   1   1   0:00:05 ago", limits) is True


# ---------- overnight: 800G allows FEC bins 0 to 5 ----------

def test_overnight_800g_allows_bin_5_and_fails_bin_6():
    for key in ("800G", "800G-SONIC"):
        limits = checks.limits_for(key, True)
        assert _fails_with("fec_bins", "  Bin5   3   1   0:00:05 ago", limits) is False
        assert _fails_with("fec_bins", "  Bin6   1   1   0:00:05 ago", limits) is True


def test_overnight_changes_only_the_fec_bins():
    night = checks.limits_for("800G", True)
    day = checks.limits_for("800G", False)
    assert night["fec_bin"] == 6
    assert day == checks.LIMITS["800G"]
    assert checks.LIMITS["800G"]["fec_bin"] == 5   # The normal row is left as it was.
    del night["fec_bin"]
    del day["fec_bin"]
    assert night == day


def test_only_the_800g_switches_have_an_overnight_rule():
    assert sorted(checks.OVERNIGHT) == ["800G", "800G-SONIC"]


# ---------- lane_power on Arista 800G: TX then RX for each lane, no lane numbers ----------

def _arista_lines(tx, rx):
    # What "transceiver dom | grep -i optical" prints for one port: TX then RX per lane.
    lines = []
    for lane in range(8):
        lines.append("   Optical TX power                          %s dBm" % tx[lane])
        lines.append("   Optical RX power                          %s dBm" % rx[lane])
    return lines


def test_arista_lane_power_less_than_2_db_apart_passes():
    lines = _arista_lines(["1.51"] * 8, ["-0.48"] * 8)   # 1.99 dB apart
    assert _failing([PortOutput("lane_power", 3, lines, 16)]) == []


def test_arista_lane_power_pairs_each_tx_with_the_rx_after_it():
    rx = ["1.50"] * 8
    rx[5] = "-0.50"   # Lane 6 is exactly 2 dB apart.
    lines = _arista_lines(["1.50"] * 8, rx)
    assert _failing([PortOutput("lane_power", 3, lines, 16)]) == [3]


# ---------- notes: why each failing port failed ----------

def test_note_gives_the_worst_ber_of_a_port():
    lanes = []
    for lane in range(8):
        lanes.append("  Pre-FEC bit error rate      1.00E-09")
    lanes[2] = "  Pre-FEC bit error rate      1.20E-06"
    lanes[6] = "  Pre-FEC bit error rate      3.40E-06"
    assert _notes([PortOutput("ber", 4, lanes, 8)]) == ["Pre-FEC BER 3.40E-06"]


def test_note_lists_each_kind_of_failure_once_in_test_order():
    ber = PortOutput("ber", 2, ["  Pre-FEC bit error rate      2.50E-06"], 1)
    rx = ["1.5"] * 8
    rx[4] = "-2.36"   # 3.86 dB below its Tx
    power = PortOutput("lane_power", 2, _dom_lines(["1.5"] * 8, rx), 16)
    assert _notes([ber, power]) == ["Pre-FEC BER 2.50E-06; Tx/Rx 3.86 dB"]


def test_note_gives_the_lowest_snr():
    lanes = ["   SNR   19.50 dB", "   SNR   23.10 dB", "   SNR   18.20 dB"]
    assert _notes([PortOutput("snr", 1, lanes, 3)]) == ["SNR 18.20 dB"]


def test_note_for_a_dom_line_names_temperature_and_power():
    line = "Et2/1      70.20      3.30      80.00    2.11      -0.50     0:00:01 ago"
    outputs = [PortOutput("dom", 1, [line], 1)]
    assert _failing(outputs) == [2]
    assert _notes(outputs) == ["Temperature 70.20 C; Tx/Rx 2.61 dB"]


def test_notes_for_failures_without_a_number():
    link = PortOutput("link", 1, ["  Interface state   down   3   0:11:15 ago"], 1)
    protocol = PortOutput("protocol", 2, ["Ethernet2/1 is down, line protocol is down"], 1)
    status = PortOutput("connected", 1, ["Et3/1   notconnect   101   full   400G   x"], 1)
    assert _notes([link, protocol, status]) == ["Link down", "Line protocol down", "Link down"]


def test_notes_for_temperature_and_fec_bins():
    case = PortOutput("case_temp", 1, ["   Case temperature   71.25 C"], 1)
    sonic = PortOutput("sonic_temp", 2, ["                Temperature: 70.5C"], 1)
    bins = ["  Bin5   2   1   0:00:05 ago", "  Bin7   1   1   0:00:05 ago"]
    fec = PortOutput("fec_bins", 3, bins, None)
    assert _notes([case, sonic, fec]) == ["Temperature 71.25 C", "Temperature 70.50 C",
                                          "FEC bin 7"]


def test_a_port_without_a_module_gets_no_note():
    link = PortOutput("link", 5, ["  Interface state   down   3   0:11:15 ago"], 1)
    no_module = PortOutput("module", 5, [], 1)
    assert checks.failing_ports([link, no_module], SPEC) == ([], [])


def test_positions_and_notes_stay_paired_when_sorted():
    late = PortOutput("ber", 9, ["  Pre-FEC bit error rate      5.00E-06"], 1)
    early = PortOutput("link", 3, ["  Interface state   down   3   0:11:15 ago"], 1)
    assert checks.failing_ports([late, early], SPEC) == ([3, 9], ["Link down",
                                                                  "Pre-FEC BER 5.00E-06"])
