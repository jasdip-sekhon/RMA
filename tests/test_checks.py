import pytest

import checks
from checks import PortOutput


# ---------- _fails: one line against one spec ----------

def test_ber_of_xe_07_passes():
    assert checks._fails("ber", "  Pre-FEC bit error rate      9.99E-07") is False


def test_ber_of_1e_06_fails():
    assert checks._fails("ber", "  Pre-FEC bit error rate      1.00E-06") is True


def test_ber_below_the_switch_floor_passes():
    # EOS writes "< 6.35E-12" when the rate is too low to measure.
    assert checks._fails("ber", "  Pre-FEC bit error rate      < 6.35E-12") is False


def test_ber_line_with_no_number_stops_the_run():
    with pytest.raises(ValueError):
        checks._fails("ber", "  Pre-FEC bit error rate      n/a")


def test_link_up_passes_and_down_fails():
    up = "  Interface state             up                      4            0:11:01 ago"
    down = "  Interface state             down                    3            0:11:15 ago"
    assert checks._fails("link", up) is False
    assert checks._fails("link", down) is True


def test_line_protocol_up_passes_and_down_or_notpresent_fails():
    up = "Ethernet2/1 is up, line protocol is up (connected)"
    down = "Ethernet5/1 is down, line protocol is down (notconnect)"
    notpresent = "Ethernet32/1 is down, line protocol is notpresent"
    assert checks._fails("protocol", up) is False
    assert checks._fails("protocol", down) is True
    assert checks._fails("protocol", notpresent) is True


def test_line_protocol_ignores_the_other_sho_int_lines():
    assert checks._fails("protocol", "  Hardware is Ethernet, address is 001c.7300.0001") is False


def test_connected_passes_and_notconnect_fails():
    ok = "Et1/1             connected    100      full   400G   400GBASE-FR4"
    bad = "Et2/1             notconnect   101      full   400G   400GBASE-FR4"
    assert checks._fails("connected", ok) is False
    assert checks._fails("connected", bad) is True


def test_power_within_2_db_passes():
    assert checks._fails("power", "Et2/2  44.42  3.33  56.00  2.00  0.00  0:00:05 ago") is False


def test_power_more_than_2_db_apart_fails():
    assert checks._fails("power", "Et2/1  44.42  3.33  59.50  2.11  -0.50  0:00:05 ago") is True


# ---------- failing_positions: which ports fail ----------

def test_a_failing_line_fails_its_port():
    outputs = [
        PortOutput("ber", 1, ["  Pre-FEC bit error rate      1.0E-11"], 1),
        PortOutput("ber", 2, ["  Pre-FEC bit error rate      2.5E-06"], 1),
    ]
    assert checks.failing_positions(outputs) == [2]


def test_one_failing_lane_fails_the_whole_port():
    lanes = []
    for lane in range(8):
        lanes.append("  Pre-FEC bit error rate      1.0E-11")
    lanes[3] = "  Pre-FEC bit error rate      3.0E-06"
    assert checks.failing_positions([PortOutput("ber", 4, lanes, 8)]) == [4]


def test_table_lines_fail_the_port_they_name():
    # One "show interfaces transceiver" command lists every port's lanes.
    table = [
        "Port      (Celsius)  (Volts)   (mA)      (dBm)     (dBm)     Last Update",
        "-----     ---------  --------  --------  --------  --------  ------------",
        "Et1/1      46.12      3.33      60.00    0.87      -0.91     0:00:05 ago",
        "Et7/3      44.42      3.33      59.50    2.11      -0.50     0:00:05 ago",
    ]
    assert checks.failing_positions([PortOutput("power", 1, table, 1)]) == [7]


def test_a_port_without_a_module_is_never_failed():
    # With no module, the SN grep prints nothing, but the link still reads "down".
    down = "  Interface state             down                    1            1:27:19 ago"
    outputs = [
        PortOutput("module", 32, [], 1),
        PortOutput("link", 32, [down], 1),
    ]
    assert checks.failing_positions(outputs) == []


def test_each_failing_port_is_listed_once_in_order():
    down = "  Interface state             down                    3            0:11:15 ago"
    outputs = [
        PortOutput("link", 9, [down], 1),
        PortOutput("ber", 3, ["  Pre-FEC bit error rate      2.0E-06"], 1),
        PortOutput("ber", 9, ["  Pre-FEC bit error rate      2.0E-06"], 1),
    ]
    assert checks.failing_positions(outputs) == [3, 9]


# ---------- SONiC lines (NVIDIA SN5640, SONiC 202412) ----------

FEC_LINE = (" Ethernet32        U     468,259             0           468,277       %s"
            "               0           9.41e-10")
STATUS_LINE = (" Ethernet32       32     100G   9100    N/A    etp5a  routed      %s       up"
               "  OSFP 8X Pluggable Transceiver         N/A")


def test_sonic_ber_reads_the_fec_pre_ber_column():
    assert checks._fails("sonic_ber", FEC_LINE % "3.01e-10") is False
    assert checks._fails("sonic_ber", FEC_LINE % "1.2e-06") is True


def test_sonic_link_reads_the_oper_column():
    assert checks._fails("sonic_link", STATUS_LINE % "up") is False
    assert checks._fails("sonic_link", STATUS_LINE % "down") is True


def _dom_lines(tx, rx):
    # What "eeprom --dom | grep -E '[RT]X[0-9]Power'" prints: RX1..RX8, then TX1..TX8.
    lines = []
    for lane in range(1, 9):
        lines.append("                RX%dPower: %sdBm" % (lane, rx[lane - 1]))
    for lane in range(1, 9):
        lines.append("                TX%dPower: %sdBm" % (lane, tx[lane - 1]))
    return lines


def test_sonic_power_within_2_db_on_every_lane_passes():
    lines = _dom_lines(["1.517"] * 8, ["1.471"] * 8)
    assert checks.failing_positions([PortOutput("sonic_power", 5, lines, 16)]) == []


def test_sonic_power_pairs_each_lanes_tx_with_its_own_rx():
    tx = ["1.5"] * 8
    rx = ["1.4"] * 8
    rx[2] = "-0.8"   # Lane 3 is 2.3 dB apart.
    lines = _dom_lines(tx, rx)
    assert checks.failing_positions([PortOutput("sonic_power", 5, lines, 16)]) == [5]
