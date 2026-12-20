import unittest
from types import SimpleNamespace
from unittest.mock import patch

from modules.channel_analyzer import analyze_channels
from modules.wifi_scanner import parse_nearby_wifi_output, scan_nearby_networks


NETSH_OUTPUT = """\
SSID 1 : Studio
    Network type            : Infrastructure
    BSSID 1                 : 00:11:22:33:44:55
         Signal             : 88%
         Radio type         : 802.11n
         Band               : 2.4 GHz
         Channel            : 1
    BSSID 2                 : 00:11:22:33:44:66
         Signal             : 42%
         Radio type         : 802.11n
         Band               : 2.4 GHz
         Channel            : 6
SSID 2 : Upstairs
    BSSID 1                 : 10:11:22:33:44:55
         Signal             : 76%
         Band               : 5 GHz
         Channel            : 44
SSID 3 : New Band
    BSSID 1                 : 20:11:22:33:44:55
         Signal             : 67%
         Band               : 6 GHz
         Channel            : 5
"""


class NearbyWifiParserTests(unittest.TestCase):
    def test_parses_multiple_access_points_and_frequency_bands(self):
        networks = parse_nearby_wifi_output(NETSH_OUTPUT)
        self.assertEqual(len(networks), 4)
        self.assertEqual(networks[0]["ssid"], "Studio")
        self.assertEqual(networks[0]["signal_strength"], 88)
        self.assertEqual(networks[0]["channel"], 1)
        self.assertEqual(networks[0]["band"], "2.4 GHz")
        self.assertEqual(networks[0]["frequency_mhz"], 2412)
        self.assertEqual(networks[2]["band"], "5 GHz")
        self.assertEqual(networks[2]["frequency_mhz"], 5220)
        self.assertEqual(networks[3]["band"], "6 GHz")
        self.assertEqual(networks[3]["frequency_mhz"], 5975)

    def test_scanner_uses_windows_bssid_scan(self):
        process_result = SimpleNamespace(
            returncode=0,
            stdout=NETSH_OUTPUT,
            stderr="",
        )
        with patch(
            "modules.wifi_scanner.platform.system", return_value="Windows"
        ), patch(
            "modules.wifi_scanner.subprocess.run",
            return_value=process_result,
        ) as run:
            result = scan_nearby_networks()

        self.assertTrue(result["success"])
        self.assertEqual(len(result["networks"]), 4)
        self.assertEqual(
            run.call_args.args[0],
            ["netsh", "wlan", "show", "networks", "mode=bssid"],
        )

    def test_scanner_distinguishes_empty_scan_from_unreadable_output(self):
        with patch(
            "modules.wifi_scanner.platform.system", return_value="Windows"
        ), patch(
            "modules.wifi_scanner.subprocess.run",
            return_value=SimpleNamespace(
                returncode=0,
                stdout="There are 0 networks currently visible.\n",
                stderr="",
            ),
        ):
            empty_result = scan_nearby_networks()
        self.assertTrue(empty_result["success"])
        self.assertEqual(empty_result["networks"], [])

        with patch(
            "modules.wifi_scanner.platform.system", return_value="Windows"
        ), patch(
            "modules.wifi_scanner.subprocess.run",
            return_value=SimpleNamespace(
                returncode=0,
                stdout="Unrecognized localized scan output",
                stderr="",
            ),
        ):
            unreadable_result = scan_nearby_networks()
        self.assertFalse(unreadable_result["success"])
        self.assertIn("could not be parsed", unreadable_result["message"])


class ChannelAnalysisTests(unittest.TestCase):
    def test_scores_overlapping_24ghz_channels_and_avoids_current_channel(self):
        networks = [
            {
                "ssid": "Office",
                "bssid": "aa:bb:cc:dd:ee:ff",
                "signal_strength": 90,
                "channel": 1,
                "band": "2.4 GHz",
                "frequency_mhz": 2412,
            },
            {
                "ssid": "Neighbor",
                "bssid": "aa:bb:cc:dd:ee:00",
                "signal_strength": 80,
                "channel": 11,
                "band": "2.4 GHz",
                "frequency_mhz": 2462,
            },
        ]
        analysis = analyze_channels(
            networks,
            current_network={
                "ssid": "Office",
                "bssid": "AA:BB:CC:DD:EE:FF",
                "channel": 1,
                "band": "2.4 GHz",
            },
        )
        channel_scores = {
            entry["channel"]: entry
            for entry in analysis["channel_distribution"]
        }
        self.assertGreater(
            channel_scores[1]["congestion_score"],
            channel_scores[6]["congestion_score"],
        )
        self.assertEqual(channel_scores[6]["overlapping_network_count"], 0)
        self.assertTrue(analysis["networks"][0]["is_current"])
        self.assertEqual(analysis["recommendations"][0]["channel"], 6)
        self.assertNotIn(
            1, [item["channel"] for item in analysis["recommendations"]]
        )

    def test_empty_scan_returns_empty_distribution_and_recommendations(self):
        analysis = analyze_channels([])
        self.assertEqual(analysis["network_count"], 0)
        self.assertEqual(analysis["channel_distribution"], [])
        self.assertEqual(analysis["recommendations"], [])

    def test_network_without_channel_is_kept_but_not_scored(self):
        analysis = analyze_channels([{
            "ssid": "Channel unavailable",
            "bssid": "00:00:00:00:00:01",
            "signal_strength": 35,
            "channel": None,
            "band": "Unknown",
            "frequency_mhz": None,
        }])
        self.assertEqual(analysis["network_count"], 1)
        self.assertIsNone(analysis["networks"][0]["channel"])
        self.assertEqual(analysis["channel_distribution"], [])


if __name__ == "__main__":
    unittest.main()
