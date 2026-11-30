from netmiko import ConnectHandler, ReadTimeout


def create_connection(device):
    connection = ConnectHandler(**device)
    # The SONiC box has no enable mode. EOS needs it for the clear counters commands.
    if device["device_type"] != "linux":
        try:
            connection.enable()
        except Exception:
            # Close the session first, so a failed enable leaves nothing open on the switch.
            connection.disconnect()
            raise
    return connection


def get_prompt(connection):
    return connection.find_prompt()


def close(connection):
    connection.disconnect()


def run(connection, cmd):
    try:
        output = connection.send_command(cmd)
    except ReadTimeout as e:
        raise RuntimeError("Timed out on: " + cmd) from e
    lines = output.splitlines()
    # EOS reports a failed command with a line starting "% ". Stopping here means an error
    # is never pasted as data or mistaken for an empty port.
    for i in range(len(lines)):
        if lines[i].startswith("% "):
            raise RuntimeError("Switch error on: " + cmd + " -> " + lines[i])
    return lines


if __name__ == "__main__":
    device = {
        "device_type": "linux",
        "host": "192.168.11.213",
        "username": "admin",
        "password": "password",
    }
    connection = create_connection(device)
    try:
        print("Connection established successfully.")
        output = run(connection, "show version")
        print("\n".join(output))
    finally:
        connection.disconnect()
