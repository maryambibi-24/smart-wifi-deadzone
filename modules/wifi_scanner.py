
import subprocess
import platform


def get_frequency(channel):

    try:
        channel = int(channel)
    except (ValueError, TypeError):
        return "Unknown"

    if 1 <= channel <= 13:
        frequency = 2407 + (channel * 5)
        return f"{frequency} MHz (2.4 GHz)"

    elif channel == 14:
        return "2484 MHz (2.4 GHz)"

    elif 32 <= channel <= 177:
        frequency = 5000 + (channel * 5)
        return f"{frequency} MHz (5 GHz)"

    return "Unknown"


def parse_wifi_output(output):

    wifi_data = {}

    for line in output.splitlines():

        if ":" not in line:
            continue

        key, value = line.split(":", 1)

        key = key.strip().lower()
        value = value.strip()

        wifi_data[key] = value

    state = wifi_data.get("state", "Unknown")

    if state.lower() != "connected":

        return {
            "success": True,
            "connected": False,
            "state": state,
            "message": "No active Wi-Fi connection found."
        }

    signal = wifi_data.get("signal", "--")

    channel = wifi_data.get("channel", "--")

    return {
        "success": True,
        "connected": True,

        "ssid": wifi_data.get("ssid", "Unknown"),
        "bssid": wifi_data.get("bssid", "Unknown"),

        "signal": signal,

        "channel": channel,

        "frequency": get_frequency(channel),

        "radio_type": wifi_data.get(
            "radio type", "Unknown"
        ),

        "receive_rate": wifi_data.get(
            "receive rate (mbps)", "Unknown"
        ),

        "transmit_rate": wifi_data.get(
            "transmit rate (mbps)", "Unknown"
        ),

        "interface": wifi_data.get(
            "name", "Unknown"
        ),

        "state": state
    }


def scan_wifi():

    if platform.system() != "Windows":

        return {
            "success": False,
            "message": "This scanner currently supports Windows only."
        }

    try:

        result = subprocess.run(
            ["netsh", "wlan", "show", "interfaces"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10
        )

        if result.returncode != 0:

            return {
                "success": False,
                "message": "Unable to retrieve Wi-Fi information."
            }

        if not result.stdout.strip():

            return {
                "success": False,
                "message": "Windows returned no Wi-Fi information."
            }

        return parse_wifi_output(result.stdout)

    except subprocess.TimeoutExpired:

        return {
            "success": False,
            "message": "Wi-Fi scanning timed out."
        }

    except Exception as error:

        return {
            "success": False,
            "message": str(error)
        }
