
import re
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
    try:
        channel_number = int(channel)
    except (TypeError, ValueError):
        channel_number = None
    band = _frequency_band(channel_number, wifi_data.get("band", ""))
    frequency_mhz = _frequency_mhz(channel_number, band)
    frequency = (
        f"{frequency_mhz} MHz ({band})"
        if frequency_mhz is not None
        else get_frequency(channel)
    )

    return {
        "success": True,
        "connected": True,

        "ssid": wifi_data.get("ssid", "Unknown"),
        "bssid": wifi_data.get("bssid", "Unknown"),

        "signal": signal,

        "channel": channel,

        "frequency": frequency,
        "frequency_band": band,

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


def _frequency_band(channel, reported_band=""):
    reported_band = reported_band.lower()
    if "6" in reported_band and "ghz" in reported_band:
        return "6 GHz"
    if "5" in reported_band and "ghz" in reported_band:
        return "5 GHz"
    if "2.4" in reported_band:
        return "2.4 GHz"
    if channel is None:
        return "Unknown"
    if 1 <= channel <= 14:
        return "2.4 GHz"
    if 32 <= channel <= 177:
        return "5 GHz"
    if 178 <= channel <= 233:
        return "6 GHz"
    return "Unknown"


def _frequency_mhz(channel, band):
    if channel is None:
        return None
    if band == "2.4 GHz":
        return 2484 if channel == 14 else 2407 + channel * 5
    if band == "5 GHz":
        return 5000 + channel * 5
    if band == "6 GHz":
        return 5950 + channel * 5
    return None


def parse_nearby_wifi_output(output):
    ssid_matches = list(re.finditer(
        r"^\s*SSID\s+\d+\s*:\s*(.*?)\s*$",
        output,
        re.IGNORECASE | re.MULTILINE,
    ))
    networks = []
    bssid_pattern = re.compile(
        r"^\s*BSSID\s+\d+\s*:\s*(.*?)\s*$",
        re.IGNORECASE | re.MULTILINE,
    )
    field_pattern = re.compile(
        r"^\s*(Signal|Channel|Band)\s*:\s*(.*?)\s*$",
        re.IGNORECASE | re.MULTILINE,
    )

    for ssid_index, ssid_match in enumerate(ssid_matches):
        block_end = (
            ssid_matches[ssid_index + 1].start()
            if ssid_index + 1 < len(ssid_matches)
            else len(output)
        )
        ssid_block = output[ssid_match.end():block_end]
        bssid_matches = list(bssid_pattern.finditer(ssid_block))

        for bssid_index, bssid_match in enumerate(bssid_matches):
            bssid_end = (
                bssid_matches[bssid_index + 1].start()
                if bssid_index + 1 < len(bssid_matches)
                else len(ssid_block)
            )
            bssid_block = ssid_block[bssid_match.end():bssid_end]
            fields = {
                match.group(1).lower(): match.group(2).strip()
                for match in field_pattern.finditer(bssid_block)
            }
            channel_match = re.search(r"\d+", fields.get("channel", ""))
            signal_match = re.search(r"\d{1,3}", fields.get("signal", ""))
            channel = int(channel_match.group()) if channel_match else None
            signal = int(signal_match.group()) if signal_match else None
            if signal is not None and not 0 <= signal <= 100:
                signal = None

            band = _frequency_band(channel, fields.get("band", ""))
            bssid = bssid_match.group(1).strip()
            if not bssid:
                continue
            networks.append({
                "ssid": ssid_match.group(1).strip(),
                "bssid": bssid,
                "signal_strength": signal,
                "channel": channel,
                "band": band,
                "frequency_mhz": _frequency_mhz(channel, band),
            })

    return networks


def scan_nearby_networks():
    if platform.system() != "Windows":
        return {
            "success": False,
            "message": "Nearby Wi-Fi scanning currently requires Windows netsh."
        }

    try:
        result = subprocess.run(
            ["netsh", "wlan", "show", "networks", "mode=bssid"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "message": "Nearby Wi-Fi scanning timed out."
        }
    except OSError as error:
        return {
            "success": False,
            "message": f"Unable to start Windows Wi-Fi scanning: {error}"
        }

    if result.returncode != 0:
        message = result.stderr.strip() or "Windows could not scan nearby networks."
        return {"success": False, "message": message}

    if not result.stdout.strip():
        return {
            "success": False,
            "message": "Windows returned no nearby-network scan information."
        }

    networks = parse_nearby_wifi_output(result.stdout)
    if not networks and not re.search(
        r"\bThere are\s+0\s+networks?\b",
        result.stdout,
        re.IGNORECASE,
    ):
        return {
            "success": False,
            "message": (
                "Windows returned scan data that could not be parsed. "
                "Check the adapter and Windows display-language support."
            )
        }

    return {
        "success": True,
        "networks": networks,
    }
