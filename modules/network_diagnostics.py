import platform
import re
import socket
import subprocess
import time


def run_ping(host="1.1.1.1", count=4):
    system = platform.system().lower()
    command = (
        ["ping", "-n", str(count), "-w", "2000", host]
        if "windows" in system
        else ["ping", "-c", str(count), "-W", "2", host]
    )

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=count * 3 + 5,
            encoding="utf-8",
            errors="replace",
        )
        return result.stdout + result.stderr
    except (subprocess.TimeoutExpired, OSError):
        return ""


def check_internet():
    started = time.monotonic()
    try:
        socket.create_connection(("1.1.1.1", 53), timeout=5).close()
        elapsed = round((time.monotonic() - started) * 1000, 2)
        return {
            "test": "Internet",
            "status": "Success",
            "value": f"{elapsed} ms",
            "details": "Internet connectivity is available.",
        }
    except OSError:
        return {
            "test": "Internet",
            "status": "Failed",
            "value": "Unavailable",
            "details": "Internet connectivity could not be confirmed.",
        }


def get_default_gateway():
    if platform.system().lower() == "windows":
        command = ["route", "print", "-4"]
        gateway_pattern = re.compile(
            r"^\s*0\.0\.0\.0\s+0\.0\.0\.0\s+"
            r"((?:\d{1,3}\.){3}\d{1,3})\s+",
            re.MULTILINE,
        )
    else:
        command = ["ip", "route", "show", "default"]
        gateway_pattern = re.compile(
            r"^\s*default\s+via\s+"
            r"((?:\d{1,3}\.){3}\d{1,3})\b",
            re.MULTILINE,
        )

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=5,
            encoding="utf-8",
            errors="replace",
        )
    except (subprocess.TimeoutExpired, OSError):
        return None

    if result.returncode != 0:
        return None
    match = gateway_pattern.search(result.stdout)
    return match.group(1) if match else None


def _packet_loss_from_output(output):
    windows = re.search(
        r"Lost\s*=\s*\d+\s*\((\d+(?:\.\d+)?)%\s*loss\)",
        output,
        re.I,
    )
    linux = re.search(r"([\d.]+)%\s*packet loss", output, re.I)
    if windows:
        return float(windows.group(1))
    if linux:
        return float(linux.group(1))
    return None


def check_gateway():
    gateway = get_default_gateway()
    if not gateway:
        return {
            "test": "Gateway",
            "status": "Unknown",
            "value": "Unavailable",
            "details": "A default gateway could not be identified.",
            "connected": None,
        }

    packet_loss = _packet_loss_from_output(run_ping(gateway, count=3))
    if packet_loss is None:
        return {
            "test": "Gateway",
            "status": "Unknown",
            "value": gateway,
            "details": "Gateway reachability could not be determined.",
            "connected": None,
        }

    connected = packet_loss < 100
    return {
        "test": "Gateway",
        "status": "Success" if connected else "Failed",
        "value": gateway,
        "details": (
            f"Gateway responded with {packet_loss:.1f}% packet loss."
            if connected
            else "No ping response was received from the default gateway."
        ),
        "connected": connected,
    }


def measure_latency():
    output = run_ping()
    windows = re.search(r"Average\s*=\s*(\d+)\s*ms", output, re.I)
    linux = re.search(r"=\s*[\d.]+/([\d.]+)/[\d.]+", output)

    if windows:
        latency = float(windows.group(1))
    elif linux:
        latency = float(linux.group(1))
    else:
        return {
            "test": "Latency",
            "status": "Failed",
            "value": "--",
            "details": "No successful ping response was received.",
        }

    return {
        "test": "Latency",
        "status": "Success",
        "value": f"{latency:.1f} ms",
        "details": "Average round-trip latency.",
    }


def measure_packet_loss():
    output = run_ping()
    loss = _packet_loss_from_output(output)
    if loss is None:
        return {
            "test": "Packet Loss",
            "status": "Failed",
            "value": "--",
            "details": "Packet-loss information could not be determined.",
        }

    return {
        "test": "Packet Loss",
        "status": "Success",
        "value": f"{loss:.1f}%",
        "details": "Percentage of ping packets lost.",
    }


def test_dns(domain="google.com"):
    started = time.monotonic()
    try:
        address = socket.gethostbyname(domain)
        elapsed = round((time.monotonic() - started) * 1000, 2)
        return {
            "test": "DNS",
            "status": "Success",
            "value": f"{elapsed:.1f} ms",
            "details": f"{domain} resolved to {address}.",
        }
    except socket.gaierror:
        return {
            "test": "DNS",
            "status": "Failed",
            "value": "Unavailable",
            "details": f"{domain} could not be resolved.",
        }
