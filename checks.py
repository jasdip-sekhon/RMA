import re
from dataclasses import dataclass
from typing import List, Optional

LIMITS = {
    "200G":       {"ber": 1e-6, "power_db": 2.0, "temp_c": 70.0},
    "400G":       {"ber": 1e-6, "power_db": 2.0, "temp_c": 70.0, "fec_bin": 8},
    "800G":       {"ber": 1e-6, "power_db": 2.0, "temp_c": 70.0, "fec_bin": 5, "snr_db": 20.0},
    "800G-SONIC": {"ber": 1e-6, "power_db": 2.0, "temp_c": 70.0, "fec_bin": 5},
}

# What an overnight run changes. The 800G switches allow FEC bins 0 to 5 overnight.
OVERNIGHT = {
    "800G":       {"fec_bin": 6},
    "800G-SONIC": {"fec_bin": 6},
}


def limits_for(template_key, overnight):
    limits = dict(LIMITS[template_key])   # A copy, so LIMITS itself never changes.
    if overnight:
        limits.update(OVERNIGHT[template_key])
    return limits


@dataclass(frozen=True)
class PortOutput:
    check: str                      # See _fails, or "module" for the serial number step
    position: int                   # The port's place in test order, 1 for the first
    lines: List[str]                # What the switch printed for that command
    lines_per_port: Optional[int]   # From the step. Only "module" uses it.


def _fails(check, line, limits):
    words = line.split()
    if check == "ber":
        # Pre-FEC bit error rate   < 6.35E-12
        result = float(words[len(words) - 1]) >= limits["ber"]
    elif check == "link":
        # Interface state   up   4   0:11:01 ago
        result = words[2] != "up"
    elif check == "protocol":
        # Ethernet5/1 is down, line protocol is down (notconnect)
        result = "line protocol is" in line and "line protocol is up" not in line
    elif check == "connected":
        # Et2/1   notconnect   101   full   400G   400GBASE-FR4
        result = "connected" not in words
    elif check == "dom":
        # Port, temp, volts, bias, Tx, Rx:   Et2/1   44.42   3.33   59.50   2.11   -0.50
        result = (float(words[1]) >= limits["temp_c"]
                  or abs(float(words[4]) - float(words[5])) >= limits["power_db"])
    elif check == "snr":
        # SNR   23.67 dB
        result = float(words[1]) <= limits["snr_db"]
    elif check == "case_temp":
        # Case temperature   48.95 C
        result = float(words[2]) >= limits["temp_c"]
    elif check == "sonic_ber":
        # IFACE STATE FEC_CORR FEC_UNCORR FEC_SYMBOL_ERR FEC_PRE_BER ...
        result = float(words[5]) >= limits["ber"]
    elif check == "sonic_link":
        # Interface Lanes Speed MTU FEC Alias Vlan Oper Admin ...
        result = words[7] != "up"
    elif check == "sonic_temp":
        # Temperature: 53.117C
        result = float(line.split(":")[1].strip().rstrip("C")) >= limits["temp_c"]
    elif check == "fec_bins":
        # Bin5   1   1   0:00:05 ago,  Bin16+ ...,  or SONiC's  BIN5   1
        match = re.match(r"\s*bin(\d+)\S*\s+([\d,]+)", line, re.IGNORECASE)
        result = (match is not None and int(match.group(1)) >= limits["fec_bin"]
                  and int(match.group(2).replace(",", "")) > 0)
    else:
        raise ValueError("Unknown check: " + check)
    return result


def _table_port(line):
    # Table lines start with the port, such as "Et7/3". Header lines don't.
    port = None
    match = re.match(r"Et(\d+)/", line)
    if match is not None:
        port = int(match.group(1))
    return port


def _lane_power_fails(lines, limit_db):
    # Each lane's Tx and Rx are on separate lines, with the lanes in order: SONiC prints
    # "RX1Power: 1.804dBm" .. RX8, then TX1 .. TX8, and Arista 800G prints
    # "Optical TX power  1.51 dBm" then "Optical RX power  1.69 dBm" for each lane. So the
    # nth Tx and the nth Rx are the same lane.
    tx = []
    rx = []
    for i in range(len(lines)):
        match = re.search(r"([RT])X\d*\s*power:?\s*(\S+?)\s*dBm", lines[i], re.IGNORECASE)
        if match is not None and match.group(1).upper() == "T":
            tx.append(float(match.group(2)))
        elif match is not None:
            rx.append(float(match.group(2)))
        else:
            pass   # Not a power line.
    lanes = len(tx)
    if len(rx) < lanes:
        lanes = len(rx)
    result = False
    for lane in range(lanes):
        if abs(tx[lane] - rx[lane]) >= limit_db:
            result = True
    return result


def _failures(output, limits):
    failed = []
    if output.check == "lane_power":
        if _lane_power_fails(output.lines, limits["power_db"]):
            failed.append(output.position)
    else:
        for i in range(len(output.lines)):
            line = output.lines[i]
            if output.check == "connected" or output.check == "dom":
                # One command lists every port, so each line names its port. On 200G and
                # 400G the ports are 1 to 32 in order, so the number is also its position.
                port = _table_port(line)
                if port is not None and _fails(output.check, line, limits):
                    failed.append(port)
            elif _fails(output.check, line, limits):
                failed.append(output.position)
            else:
                pass   # The line passes.
    return failed


def failing_positions(outputs, limits):
    empty = []
    failed = []
    for i in range(len(outputs)):
        output = outputs[i]
        if output.check == "module":
            # With no module the SN grep prints less than a full block, but the link and
            # BER lines still print. A port with no module is left blank, not failed.
            if len(output.lines) < output.lines_per_port:
                empty.append(output.position)
        else:
            failed = failed + _failures(output, limits)
    result = []
    for i in range(len(failed)):
        if failed[i] not in empty and failed[i] not in result:
            result.append(failed[i])
    result.sort()
    return result
