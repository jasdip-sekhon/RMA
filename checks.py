import re
from dataclasses import dataclass
from typing import List, Optional

# The pass/fail specs. The yellow highlights in the master templates use the same limits.
BER_LIMIT = 1e-6        # 1E-06 or worse fails. Any xE-07 passes.
POWER_LIMIT_DB = 2.0    # Tx and Rx more than 2 dB apart fails. Exactly 2 passes.


@dataclass(frozen=True)
class PortOutput:
    check: str                      # See _fails, or "module" for the serial number step
    position: int                   # The port's place in test order, 1 for the first
    lines: List[str]                # What the switch printed for that command
    lines_per_port: Optional[int]   # From the step. Only "module" uses it.


def _fails(check, line):
    words = line.split()
    if check == "ber":
        # "  Pre-FEC bit error rate      < 6.35E-12"
        result = float(words[len(words) - 1]) >= BER_LIMIT
    elif check == "link":
        # "  Interface state             up                      4            0:11:01 ago"
        result = words[2] != "up"
    elif check == "protocol":
        # "Ethernet5/1 is down, line protocol is down (notconnect)". The other lines that
        # "sho int" prints don't mention the line protocol, so they pass.
        result = "line protocol is" in line and "line protocol is up" not in line
    elif check == "connected":
        # "Et2/1             notconnect   101      full   400G   400GBASE-FR4"
        result = "connected" not in words
    elif check == "power":
        # "Et2/1      44.42      3.33      59.50    2.11      -0.50     0:00:05 ago"
        result = abs(float(words[4]) - float(words[5])) > POWER_LIMIT_DB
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


def _failures(output):
    failed = []
    for i in range(len(output.lines)):
        line = output.lines[i]
        if output.check == "connected" or output.check == "power":
            # One command lists every port, so each line names its port. On 200G and 400G
            # the ports are 1 to 32 in order, so the port number is also its position.
            port = _table_port(line)
            if port is not None and _fails(output.check, line):
                failed.append(port)
        elif _fails(output.check, line):
            failed.append(output.position)
        else:
            pass   # The line passes.
    return failed


def failing_positions(outputs):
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
            failed = failed + _failures(output)
    result = []
    for i in range(len(failed)):
        if failed[i] not in empty and failed[i] not in result:
            result.append(failed[i])
    result.sort()
    return result
