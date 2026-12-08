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


def _line_failures(check, line, limits):
    # What fails on one line, as (label, badness, note) tuples. A higher badness is worse,
    # so a port's note keeps its worst reading of each kind. An empty list means it passes.
    words = line.split()
    found = []
    if check == "ber" or check == "sonic_ber":
        # Pre-FEC bit error rate   < 6.35E-12
        # IFACE STATE FEC_CORR FEC_UNCORR FEC_SYMBOL_ERR FEC_PRE_BER ...
        if check == "ber":
            ber = float(words[len(words) - 1])
        else:
            ber = float(words[5])
        if ber >= limits["ber"]:
            found.append(("ber", ber, "Pre-FEC BER %.2E" % ber))
    elif check == "link" or check == "sonic_link":
        # Interface state   up   4   0:11:01 ago
        # Interface Lanes Speed MTU FEC Alias Vlan Oper Admin ...
        if check == "link":
            state = words[2]
        else:
            state = words[7]
        if state != "up":
            found.append(("link", 0.0, "Link down"))
    elif check == "connected":
        # Et2/1   notconnect   101   full   400G   400GBASE-FR4
        if "connected" not in words:
            found.append(("link", 0.0, "Link down"))
    elif check == "protocol":
        if "line protocol is" in line and "line protocol is up" not in line:
            found.append(("protocol", 0.0, "Line protocol down"))
    elif check == "dom":
        # Port, temp, volts, bias, Tx, Rx:   Et2/1   44.42   3.33   59.50   2.11   -0.50
        temp = float(words[1])
        gap = abs(float(words[4]) - float(words[5]))
        if temp >= limits["temp_c"]:
            found.append(("temp", temp, "Temperature %.2f C" % temp))
        if gap >= limits["power_db"]:
            found.append(("power", gap, "Tx/Rx %.2f dB" % gap))
    elif check == "snr":
        # SNR   23.67 dB. The lowest SNR is the worst.
        snr = float(words[1])
        if snr <= limits["snr_db"]:
            found.append(("snr", -snr, "SNR %.2f dB" % snr))
    elif check == "case_temp" or check == "sonic_temp":
        # Case temperature   48.95 C,  or SONiC's  Temperature: 53.117C
        if check == "case_temp":
            temp = float(words[2])
        else:
            temp = float(line.split(":")[1].strip().rstrip("C"))
        if temp >= limits["temp_c"]:
            found.append(("temp", temp, "Temperature %.2f C" % temp))
    elif check == "fec_bins":
        # Bin5   1   1   0:00:05 ago,  Bin16+ ...,  or SONiC's  BIN5   1
        match = re.match(r"\s*bin(\d+)\S*\s+([\d,]+)", line, re.IGNORECASE)
        if match is not None:
            bin_number = int(match.group(1))
            count = int(match.group(2).replace(",", ""))
            if bin_number >= limits["fec_bin"] and count > 0:
                found.append(("fec", float(bin_number), "FEC bin %d" % bin_number))
    else:
        raise ValueError("Unknown check: " + check)
    return found


def _table_port(line):
    # Table lines start with the port, such as "Et7/3". Header lines don't.
    port = None
    match = re.match(r"Et(\d+)/", line)
    if match is not None:
        port = int(match.group(1))
    return port


def _worst_lane_power_gap(lines):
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
    worst = -1.0
    for lane in range(lanes):
        gap = abs(tx[lane] - rx[lane])
        if gap > worst:
            worst = gap
    return worst


def _failures(output, limits):
    # Each failure as (position, label, badness, note).
    failed = []
    if output.check == "lane_power":
        gap = _worst_lane_power_gap(output.lines)
        if gap >= limits["power_db"]:
            failed.append((output.position, "power", gap, "Tx/Rx %.2f dB" % gap))
    else:
        for i in range(len(output.lines)):
            line = output.lines[i]
            position = output.position
            if output.check == "connected" or output.check == "dom":
                # One command lists every port, so each line names its port. On 200G and
                # 400G the ports are 1 to 32 in order, so the number is also its position.
                position = _table_port(line)
            if position is not None:
                found = _line_failures(output.check, line, limits)
                for j in range(len(found)):
                    label, badness, note = found[j]
                    failed.append((position, label, badness, note))
    return failed


def _keep_worst(kept, label, badness, note):
    # kept holds one [label, badness, note] per kind of failure, in the order first seen.
    index = -1
    for i in range(len(kept)):
        if kept[i][0] == label:
            index = i
    if index == -1:
        kept.append([label, badness, note])
    elif badness > kept[index][1]:
        kept[index] = [label, badness, note]
    else:
        pass   # The reading already kept is as bad or worse.


def failing_ports(outputs, limits):
    # The failing positions in order, and a note for each, such as
    # "Pre-FEC BER 2.50E-06; Tx/Rx 3.86 dB".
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
    kept = {}
    for i in range(len(failed)):
        position, label, badness, note = failed[i]
        if position not in empty:
            if position not in kept:
                kept[position] = []
            _keep_worst(kept[position], label, badness, note)
    positions = sorted(kept)
    notes = []
    for i in range(len(positions)):
        parts = []
        for j in range(len(kept[positions[i]])):
            parts.append(kept[positions[i]][j][2])
        notes.append("; ".join(parts))
    return positions, notes
