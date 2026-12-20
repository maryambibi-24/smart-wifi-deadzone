import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import app as wifi_app
import database.db as database
from modules.network_diagnostics import check_gateway, get_default_gateway
from modules.performance_comparison import (
    build_performance_snapshot,
    compare_performance_snapshots,
)


class PerformanceComparisonModelTests(unittest.TestCase):
    def test_builds_metrics_and_computes_directional_improvements(self):
        baseline = build_performance_snapshot(
            {"success": True, "connected": True, "signal": "50%"},
            {
                "gateway": {"connected": False},
                "internet": {"status": "Failed"},
                "latency": {"value": "100 ms"},
                "packet_loss": {"value": "10.0%"},
                "dns": {"status": "Failed"},
            },
        )
        after = build_performance_snapshot(
            {"success": True, "connected": True, "signal": "75%"},
            {
                "gateway": {"connected": True},
                "internet": {"status": "Success"},
                "latency": {"value": "40 ms"},
                "packet_loss": {"value": "0.0%"},
                "dns": {"status": "Success"},
            },
        )
        differences = compare_performance_snapshots(baseline, after)

        self.assertEqual(differences["signal_strength"]["change"], 25)
        self.assertEqual(
            differences["average_latency_ms"]["improvement_percent"], 60
        )
        self.assertEqual(
            differences["packet_loss_percent"]["improvement_percent"], 100
        )
        self.assertEqual(
            differences["gateway_connectivity"]["status"], "improved"
        )
        self.assertEqual(
            differences["internet_connectivity"]["status"], "improved"
        )
        self.assertEqual(differences["dns_response"]["status"], "improved")

    def test_missing_measurements_are_reported_as_unavailable(self):
        result = compare_performance_snapshots(
            {"signal_strength": None, "average_latency_ms": 0},
            {"signal_strength": 80, "average_latency_ms": 10},
        )
        self.assertEqual(result["signal_strength"]["status"], "unavailable")
        self.assertIsNone(result["average_latency_ms"]["improvement_percent"])

    def test_gateway_connectivity_uses_default_gateway_ping(self):
        with patch(
            "modules.network_diagnostics.get_default_gateway",
            return_value="192.168.1.1",
        ), patch(
            "modules.network_diagnostics.run_ping",
            return_value="Packets: Sent = 3, Received = 3, Lost = 0 (0% loss)",
        ) as ping:
            result = check_gateway()
        self.assertTrue(result["connected"])
        self.assertEqual(result["status"], "Success")
        ping.assert_called_once_with("192.168.1.1", count=3)

    def test_default_gateway_is_parsed_from_windows_route_table(self):
        route_output = """\
IPv4 Route Table
Network Destination        Netmask          Gateway       Interface  Metric
0.0.0.0                    0.0.0.0          192.168.1.1   192.168.1.20     25
"""
        with patch(
            "modules.network_diagnostics.platform.system",
            return_value="Windows",
        ), patch(
            "modules.network_diagnostics.subprocess.run",
            return_value=SimpleNamespace(
                returncode=0, stdout=route_output
            ),
        ):
            self.assertEqual(get_default_gateway(), "192.168.1.1")


class PerformanceComparisonApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_database_path = database.DATABASE_PATH
        database.DATABASE_PATH = os.path.join(
            self.temp_dir.name, "performance.sqlite"
        )
        database.initialize_database()
        database.initialize_mapping_tables()
        self.client = wifi_app.app.test_client()
        connection = database.get_db_connection()
        project_id = connection.execute(
            "INSERT INTO projects (project_name) VALUES (?)",
            ("Comparison test",),
        ).lastrowid
        self.floor_id = connection.execute(
            "INSERT INTO floor_plans (project_id, floor_name, filename) "
            "VALUES (?, ?, ?)",
            (project_id, "Ground", ""),
        ).lastrowid
        connection.commit()
        connection.close()

    def tearDown(self):
        database.DATABASE_PATH = self.original_database_path
        self.temp_dir.cleanup()

    def test_baseline_after_capture_and_floor_scoped_history(self):
        wifi_before = {"success": True, "connected": True, "signal": "50%"}
        wifi_after = {"success": True, "connected": True, "signal": "75%"}
        gateway_before = {"connected": False, "status": "Failed"}
        gateway_after = {"connected": True, "status": "Success"}
        internet_before = {"status": "Failed", "value": "Unavailable"}
        internet_after = {"status": "Success", "value": "20 ms"}
        latency_before = {"status": "Success", "value": "100 ms"}
        latency_after = {"status": "Success", "value": "40 ms"}
        loss_before = {"status": "Success", "value": "10.0%"}
        loss_after = {"status": "Success", "value": "0.0%"}
        dns_before = {"status": "Failed", "value": "Unavailable"}
        dns_after = {"status": "Success", "value": "8 ms"}

        with patch.object(
            wifi_app, "scan_wifi", side_effect=[wifi_before, wifi_after]
        ), patch.object(
            wifi_app, "check_gateway",
            side_effect=[gateway_before, gateway_after],
        ), patch.object(
            wifi_app, "check_internet",
            side_effect=[internet_before, internet_after],
        ), patch.object(
            wifi_app, "measure_latency",
            side_effect=[latency_before, latency_after],
        ), patch.object(
            wifi_app, "measure_packet_loss",
            side_effect=[loss_before, loss_after],
        ), patch.object(
            wifi_app, "test_dns", side_effect=[dns_before, dns_after]
        ):
            baseline_response = self.client.post(
                "/api/performance-comparisons/baseline",
                json={
                    "floor_id": self.floor_id,
                    "title": "Router repositioned",
                },
            )
            self.assertEqual(baseline_response.status_code, 201)
            saved_baseline = baseline_response.get_json()["comparison"]
            self.assertEqual(saved_baseline["floor_id"], self.floor_id)
            self.assertEqual(saved_baseline["baseline"]["signal_strength"], 50)
            self.assertIsNone(saved_baseline["after"])

            comparison_id = saved_baseline["id"]
            after_response = self.client.post(
                f"/api/performance-comparisons/{comparison_id}/after"
            )
            self.assertEqual(after_response.status_code, 200)
            result = after_response.get_json()["comparison"]

        self.assertEqual(result["after"]["signal_strength"], 75)
        self.assertEqual(result["differences"]["signal_strength"]["change"], 25)
        self.assertEqual(
            result["differences"]["average_latency_ms"]["improvement_percent"],
            60,
        )
        self.assertEqual(result["differences"]["gateway_connectivity"]["status"], "improved")

        history = self.client.get(
            f"/api/performance-comparisons?floor_id={self.floor_id}"
        ).get_json()["comparisons"]
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["id"], comparison_id)
        self.assertIsNotNone(history[0]["after"])

        duplicate = self.client.post(
            f"/api/performance-comparisons/{comparison_id}/after"
        )
        self.assertEqual(duplicate.status_code, 409)

        deleted = self.client.delete(f"/api/floors/{self.floor_id}")
        self.assertEqual(deleted.status_code, 200)
        connection = database.get_db_connection()
        self.assertEqual(
            connection.execute(
                "SELECT COUNT(*) FROM network_performance_comparisons"
            ).fetchone()[0],
            0,
        )
        self.assertEqual(
            connection.execute(
                "SELECT COUNT(*) FROM network_performance_snapshots"
            ).fetchone()[0],
            0,
        )
        connection.close()

    def test_performance_comparison_page_loads(self):
        response = self.client.get("/performance-comparison")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Capture Baseline", response.data)


if __name__ == "__main__":
    unittest.main()
