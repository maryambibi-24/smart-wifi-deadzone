import io
import os
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

import app as wifi_app
import database.db as database


class RouterRecommendationApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_database_path = database.DATABASE_PATH
        self.original_upload_folder = wifi_app.app.config["UPLOAD_FOLDER"]
        database.DATABASE_PATH = os.path.join(self.temp_dir.name, "test.sqlite")
        wifi_app.app.config["UPLOAD_FOLDER"] = os.path.join(
            self.temp_dir.name, "floorplans"
        )
        os.makedirs(wifi_app.app.config["UPLOAD_FOLDER"])
        database.initialize_database()
        database.initialize_mapping_tables()
        self.client = wifi_app.app.test_client()
        connection = database.get_db_connection()
        connection.execute(
            "INSERT INTO projects (project_name, building_name) VALUES (?, ?)",
            ("Test survey", "Test building"),
        )
        connection.commit()
        connection.close()

    def tearDown(self):
        database.DATABASE_PATH = self.original_database_path
        wifi_app.app.config["UPLOAD_FOLDER"] = self.original_upload_folder
        self.temp_dir.cleanup()

    def create_survey(self):
        image_name = "test-plan.png"
        Image.new("RGB", (300, 200), color="white").save(
            os.path.join(wifi_app.app.config["UPLOAD_FOLDER"], image_name)
        )
        connection = database.get_db_connection()
        project_id = connection.execute(
            "SELECT id FROM projects ORDER BY id LIMIT 1"
        ).fetchone()["id"]
        floor_plan_id = connection.execute(
            "INSERT INTO floor_plans (project_id, filename) VALUES (?, ?)",
            (project_id, image_name),
        ).lastrowid
        measurements = [
            ("Office", 20, 20, 90),
            ("Hallway", 75, 25, 32),
            ("Bedroom", 75, 80, 48),
        ]
        point_ids = []
        for name, x, y, signal in measurements:
            point_id = connection.execute(
                "INSERT INTO map_points "
                "(project_id, floor_plan_id, location_name, x_percent, y_percent) "
                "VALUES (?, ?, ?, ?, ?)",
                (project_id, floor_plan_id, name, x, y),
            ).lastrowid
            point_ids.append(point_id)
            connection.execute(
                "INSERT INTO wifi_readings "
                "(project_id, floor_plan_id, map_point_id, location_name, signal_strength) "
                "VALUES (?, ?, ?, ?, ?)",
                (project_id, floor_plan_id, point_id, name, signal),
            )
        connection.execute(
            "INSERT INTO router_positions "
            "(floor_plan_id, project_id, x_percent, y_percent) VALUES (?, ?, ?, ?)",
            (floor_plan_id, project_id, 20, 20),
        )
        connection.commit()
        connection.close()
        return point_ids

    def test_relocation_and_access_point_return_ranked_predictions(self):
        self.create_survey()
        for endpoint, expected_mode in (
            ("/api/router-recommendations/relocation", "relocation"),
            ("/api/router-recommendations/access-point", "access_point"),
        ):
            response = self.client.post(endpoint, json={})
            self.assertEqual(response.status_code, 200)
            result = response.get_json()
            self.assertTrue(result["success"])
            self.assertEqual(result["mode"], expected_mode)
            self.assertGreaterEqual(len(result["recommendations"]), 1)
            self.assertIn("estimated_signal_strength", result["recommended"]["predicted_points"][0])
            self.assertIn("not measured", " ".join(result["model"]["assumptions"]).lower())
            for prediction in result["recommended"]["predicted_points"]:
                self.assertGreaterEqual(prediction["estimated_signal_strength"], 0)
                self.assertLessEqual(prediction["estimated_signal_strength"], 100)
                if expected_mode == "access_point":
                    self.assertGreaterEqual(
                        prediction["estimated_signal_strength"],
                        prediction["measured_signal_strength"],
                    )

    def test_insufficient_measurements_and_invalid_map_point_ids(self):
        point_ids = self.create_survey()
        response = self.client.post(
            "/api/router-recommendations/relocation",
            json={"map_point_ids": [point_ids[0]]},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("at least 2", response.get_json()["message"].lower())

        response = self.client.post(
            "/api/router-recommendations/relocation",
            json={"map_point_ids": [999999]},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("map point IDs", response.get_json()["message"])

        response = self.client.post(
            "/api/router-recommendations/relocation",
            json={"map_point_ids": [float(point_ids[0]) + 0.5]},
        )
        self.assertEqual(response.status_code, 400)

    def test_missing_floorplan_and_invalid_coordinates(self):
        response = self.client.post(
            "/api/router-recommendations/relocation", json={}
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("Upload a floor plan", response.get_json()["message"])

        response = self.client.post(
            "/api/router-position",
            json={"x_percent": 101, "y_percent": 40},
        )
        self.assertEqual(response.status_code, 400)

    def test_floorplan_record_with_missing_image_is_rejected(self):
        connection = database.get_db_connection()
        project_id = connection.execute(
            "SELECT id FROM projects ORDER BY id LIMIT 1"
        ).fetchone()["id"]
        connection.execute(
            "INSERT INTO floor_plans (project_id, filename) VALUES (?, ?)",
            (project_id, "missing.png"),
        )
        connection.commit()
        connection.close()

        response = self.client.post(
            "/api/router-recommendations/relocation", json={}
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("image could not be read", response.get_json()["message"])

    def test_router_position_and_recommendation_history_persist(self):
        self.create_survey()
        response = self.client.post(
            "/api/router-position",
            json={"x_percent": 22.5, "y_percent": 18},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json()["router_position"],
            {"x_percent": 22.5, "y_percent": 18.0},
        )

        response = self.client.post(
            "/api/router-recommendations/save",
            json={
                "recommendation_type": "relocation",
                "x_percent": 50,
                "y_percent": 50,
                "coverage_score": 72.5,
                "details": {"reason": "test estimate"},
            },
        )
        self.assertEqual(response.status_code, 200)
        history = self.client.get(
            "/api/router-recommendations/history"
        ).get_json()["history"]
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["coverage_score"], 72.5)

    def test_existing_pages_and_mapping_apis_still_load(self):
        self.create_survey()
        for path in (
            "/",
            "/wifi-scanner",
            "/static/js/wifi_scanner.js",
            "/static/js/channel_analyzer.js",
            "/coverage-mapping",
            "/router-recommendation",
            "/router-simulator",
            "/static/js/router_simulator.js",
            "/performance-comparison",
            "/static/js/performance_comparison.js",
            "/diagnostics",
            "/diagnosis",
            "/history",
            "/reports",
            "/api/floorplan",
            "/api/heatmap",
            "/api/wifi/scan",
            "/api/dashboard/summary",
            "/api/diagnostics/history",
            "/api/history",
            "/api/diagnosis",
            "/api/reports/summary",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                response.close()
        floorplan = self.client.get("/api/floorplan").get_json()
        self.assertEqual(floorplan["width"], 300)
        self.assertEqual(floorplan["height"], 200)

    def test_interference_scan_persists_networks_and_analysis(self):
        networks = [{
            "ssid": "Office",
            "bssid": "00:11:22:33:44:55",
            "signal_strength": 88,
            "channel": 1,
            "band": "2.4 GHz",
            "frequency_mhz": 2412,
        }, {
            "ssid": "Neighbor",
            "bssid": "00:11:22:33:44:66",
            "signal_strength": 63,
            "channel": 6,
            "band": "2.4 GHz",
            "frequency_mhz": 2437,
        }]
        current_network = {
            "success": True,
            "connected": True,
            "ssid": "Office",
            "bssid": "00:11:22:33:44:55",
            "channel": "1",
            "frequency": "2412 MHz (2.4 GHz)",
        }
        with patch.object(
            wifi_app,
            "scan_nearby_networks",
            return_value={"success": True, "networks": networks},
        ), patch.object(wifi_app, "scan_wifi", return_value=current_network):
            response = self.client.post("/api/wifi/interference/scan")

        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        self.assertEqual(result["analysis"]["network_count"], 2)
        self.assertTrue(result["networks"][0]["is_current"])
        self.assertEqual(result["networks"][1]["ssid"], "Neighbor")
        self.assertGreater(len(result["analysis"]["recommendations"]), 0)

        history = self.client.get(
            "/api/wifi/interference/history"
        ).get_json()["history"]
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["network_count"], 2)
        self.assertEqual(len(history[0]["networks"]), 2)
        self.assertEqual(history[0]["networks"][0]["ssid"], "Office")
        self.assertEqual(history[0]["analysis"]["current_network"]["channel"], 1)

    def test_clear_interference_history_only_deletes_current_project_scans(self):
        connection = database.get_db_connection()
        current_project_id = connection.execute(
            "SELECT id FROM projects ORDER BY id LIMIT 1"
        ).fetchone()["id"]
        other_project_id = connection.execute(
            "INSERT INTO projects (project_name) VALUES (?)",
            ("Other project",),
        ).lastrowid
        scan_ids = []
        for project_id in (current_project_id, other_project_id):
            scan_id = connection.execute(
                "INSERT INTO wifi_channel_scans "
                "(project_id, network_count, analysis_json) VALUES (?, ?, ?)",
                (project_id, 1, "{}"),
            ).lastrowid
            scan_ids.append(scan_id)
            connection.execute(
                "INSERT INTO wifi_channel_scan_networks "
                "(scan_id, ssid, bssid, band) VALUES (?, ?, ?, ?)",
                (scan_id, "Office", f"00:11:22:33:44:{project_id:02x}", "2.4 GHz"),
            )
        connection.commit()
        connection.close()

        response = self.client.delete("/api/wifi/interference/history")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["deleted_scans"], 1)
        self.assertEqual(
            self.client.get("/api/wifi/interference/history")
            .get_json()["history"],
            [],
        )
        connection = database.get_db_connection()
        self.assertEqual(
            connection.execute(
                "SELECT COUNT(*) FROM wifi_channel_scans WHERE project_id = ?",
                (other_project_id,),
            ).fetchone()[0],
            1,
        )
        self.assertEqual(
            connection.execute(
                "SELECT COUNT(*) FROM wifi_channel_scan_networks WHERE scan_id = ?",
                (scan_ids[1],),
            ).fetchone()[0],
            1,
        )
        connection.close()

    def test_existing_channel_scan_networks_get_current_flag_migration(self):
        connection = database.get_db_connection()
        project_id = connection.execute(
            "SELECT id FROM projects ORDER BY id LIMIT 1"
        ).fetchone()["id"]
        scan_id = connection.execute(
            "INSERT INTO wifi_channel_scans (project_id, analysis_json) "
            "VALUES (?, ?)",
            (project_id, "{}"),
        ).lastrowid
        connection.execute("DROP TABLE wifi_channel_scan_networks")
        connection.execute("""
            CREATE TABLE wifi_channel_scan_networks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scan_id INTEGER NOT NULL,
                ssid TEXT NOT NULL,
                bssid TEXT NOT NULL,
                signal_strength INTEGER,
                channel INTEGER,
                band TEXT NOT NULL,
                frequency_mhz INTEGER,
                FOREIGN KEY (scan_id) REFERENCES wifi_channel_scans(id)
                    ON DELETE CASCADE
            )
        """)
        connection.execute(
            "INSERT INTO wifi_channel_scan_networks "
            "(scan_id, ssid, bssid, band) VALUES (?, ?, ?, ?)",
            (scan_id, "Office", "00:11:22:33:44:55", "2.4 GHz"),
        )
        connection.commit()
        connection.close()

        database.initialize_mapping_tables()

        connection = database.get_db_connection()
        migrated_network = connection.execute(
            "SELECT is_current FROM wifi_channel_scan_networks WHERE scan_id = ?",
            (scan_id,),
        ).fetchone()
        connection.close()
        self.assertEqual(migrated_network["is_current"], 0)

    def test_floor_management_and_per_floor_measurement_history(self):
        self.create_survey()
        connection = database.get_db_connection()
        project_id = connection.execute(
            "SELECT id FROM projects ORDER BY id LIMIT 1"
        ).fetchone()["id"]
        first_floor_id = connection.execute(
            "SELECT id FROM floor_plans WHERE project_id = ? ORDER BY id LIMIT 1",
            (project_id,),
        ).fetchone()["id"]
        second_floor_id = connection.execute(
            "INSERT INTO floor_plans "
            "(project_id, floor_name, filename) VALUES (?, ?, ?)",
            (project_id, "Second Floor", "second-floor.png"),
        ).lastrowid
        Image.new("RGB", (300, 200), color="white").save(
            os.path.join(wifi_app.app.config["UPLOAD_FOLDER"], "second-floor.png")
        )
        second_point_id = connection.execute(
            "INSERT INTO map_points "
            "(project_id, floor_plan_id, location_name, x_percent, y_percent) "
            "VALUES (?, ?, ?, ?, ?)",
            (project_id, second_floor_id, "Upper Office", 50, 50),
        ).lastrowid
        connection.execute(
            "INSERT INTO wifi_readings "
            "(project_id, floor_plan_id, map_point_id, location_name, signal_strength) "
            "VALUES (?, ?, ?, ?, ?)",
            (project_id, second_floor_id, second_point_id, "Upper Office", 55),
        )
        connection.execute(
            "INSERT INTO diagnostic_tests "
            "(project_id, floor_plan_id, map_point_id, test_type, test_status) "
            "VALUES (?, ?, ?, ?, ?)",
            (project_id, second_floor_id, second_point_id, "DNS", "Success"),
        )
        connection.commit()
        connection.close()

        floors = self.client.get("/api/floors").get_json()["floors"]
        self.assertEqual([floor["floor_name"] for floor in floors], [
            "Floor", "Second Floor"
        ])
        self.assertEqual(
            len(self.client.get(
                f"/api/history?floor_id={first_floor_id}"
            ).get_json()["readings"]),
            3,
        )
        second_history = self.client.get(
            f"/api/history?floor_id={second_floor_id}"
        ).get_json()
        self.assertEqual(len(second_history["readings"]), 1)
        self.assertEqual(len(second_history["diagnostics"]), 1)
        self.assertEqual(
            self.client.get(
                f"/api/diagnostics/history?floor_id={second_floor_id}"
            ).get_json()["history"][0]["location_name"],
            "Upper Office",
        )

        self.assertTrue(
            self.client.get(
                f"/api/heatmap?floor_id={first_floor_id}"
            ).get_json()["success"]
        )
        insufficient_floor_heatmap = self.client.get(
            f"/api/heatmap?floor_id={second_floor_id}"
        )
        self.assertEqual(insufficient_floor_heatmap.status_code, 400)
        self.assertEqual(
            self.client.get(
                f"/api/dashboard/summary?floor_id={second_floor_id}"
            ).get_json()["location_count"],
            1,
        )
        self.assertTrue(
            self.client.get(
                f"/api/floorplan?floor_id={second_floor_id}"
            ).get_json()["uploaded"]
        )

        created = self.client.post(
            "/api/floors", json={"floor_name": "Attic"}
        )
        self.assertEqual(created.status_code, 201)
        created_floor_id = created.get_json()["floor"]["id"]
        renamed = self.client.patch(
            f"/api/floors/{created_floor_id}",
            json={"floor_name": "Storage"},
        )
        self.assertEqual(renamed.status_code, 200)
        self.assertEqual(renamed.get_json()["floor_name"], "Storage")
        self.assertEqual(
            self.client.delete(f"/api/floors/{created_floor_id}").status_code,
            200,
        )

    def test_floor_plan_upload_and_diagnostic_floor_association(self):
        connection = database.get_db_connection()
        project_id = connection.execute(
            "SELECT id FROM projects ORDER BY id LIMIT 1"
        ).fetchone()["id"]
        connection.execute(
            "INSERT INTO floor_plans "
            "(project_id, floor_name, filename) VALUES (?, ?, ?)",
            (project_id, "Ground", ""),
        )
        floor_id = connection.execute(
            "SELECT id FROM floor_plans WHERE project_id = ?",
            (project_id,),
        ).fetchone()["id"]
        connection.commit()
        connection.close()

        image_buffer = io.BytesIO()
        Image.new("RGB", (200, 150), color="white").save(
            image_buffer, format="PNG"
        )
        upload = self.client.post(
            "/api/floorplan/upload",
            data={
                "floor_id": str(floor_id),
                "floorplan": (io.BytesIO(image_buffer.getvalue()), "ground.png"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(upload.status_code, 200)
        self.assertEqual(upload.get_json()["floor_id"], floor_id)
        self.assertTrue(
            self.client.get(f"/api/floorplan?floor_id={floor_id}")
            .get_json()["uploaded"]
        )

        new_floor_upload = self.client.post(
            "/api/floorplan/upload",
            data={
                "floor_name": "Mezzanine",
                "floorplan": (
                    io.BytesIO(image_buffer.getvalue()),
                    "mezzanine.png",
                ),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(new_floor_upload.status_code, 200)
        self.assertNotEqual(new_floor_upload.get_json()["floor_id"], floor_id)

        connection = database.get_db_connection()
        point_id = connection.execute(
            "INSERT INTO map_points "
            "(project_id, floor_plan_id, location_name, x_percent, y_percent) "
            "VALUES (?, ?, ?, ?, ?)",
            (project_id, floor_id, "Lobby", 10, 10),
        ).lastrowid
        connection.commit()
        connection.close()
        successful_check = {
            "test": "Internet",
            "status": "Success",
            "value": "Connected",
            "details": "Available",
        }
        with patch.object(wifi_app, "check_internet", return_value=successful_check), \
             patch.object(wifi_app, "measure_latency", return_value=successful_check), \
             patch.object(wifi_app, "measure_packet_loss", return_value=successful_check), \
             patch.object(wifi_app, "test_dns", return_value=successful_check):
            response = self.client.post(
                "/api/diagnostics/run",
                json={"floor_id": floor_id, "map_point_id": point_id},
            )
        self.assertEqual(response.status_code, 200)
        diagnostics = self.client.get(
            f"/api/diagnostics/history?floor_id={floor_id}"
        ).get_json()["history"]
        self.assertEqual(len(diagnostics), 4)
        self.assertTrue(all(row["location_name"] == "Lobby" for row in diagnostics))


if __name__ == "__main__":
    unittest.main()
