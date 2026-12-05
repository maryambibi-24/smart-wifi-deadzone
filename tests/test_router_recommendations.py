import os
import tempfile
import unittest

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
                "(project_id, map_point_id, location_name, signal_strength) "
                "VALUES (?, ?, ?, ?)",
                (project_id, point_id, name, signal),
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
            "/coverage-mapping",
            "/router-recommendation",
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
        floorplan = self.client.get("/api/floorplan").get_json()
        self.assertEqual(floorplan["width"], 300)
        self.assertEqual(floorplan["height"], 200)


if __name__ == "__main__":
    unittest.main()
