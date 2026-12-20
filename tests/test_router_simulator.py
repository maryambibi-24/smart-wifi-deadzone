import os
import tempfile
import unittest

from PIL import Image

import app as wifi_app
import database.db as database
from modules.router_simulator import SimulationError, simulate_coverage


class RouterSimulatorModelTests(unittest.TestCase):
    def test_wall_crossing_reduces_the_predicted_signal(self):
        parameters = {
            "points": [],
            "current_position": None,
            "candidate_position": {"x_percent": 25, "y_percent": 50},
            "width": 100,
            "height": 100,
        }
        open_plan = simulate_coverage(**parameters)
        with_wall = simulate_coverage(
            **parameters,
            walls=[{
                "x1_percent": 50,
                "y1_percent": 0,
                "x2_percent": 50,
                "y2_percent": 100,
            }],
            wall_attenuation=10,
        )
        cell_index = 10 * 21 + 15
        self.assertAlmostEqual(
            open_plan["candidate"]["heatmap"][cell_index]["signal_strength"]
            - with_wall["candidate"]["heatmap"][cell_index]["signal_strength"],
            10,
        )

    def test_best_position_is_returned_for_selected_objective(self):
        result = simulate_coverage(
            points=[],
            current_position=None,
            candidate_position=None,
            width=300,
            height=200,
            objective="weak_areas",
            find_best=True,
        )
        self.assertEqual(result["candidate"]["position"], result["best_position"])
        self.assertGreaterEqual(result["best_score"], 0)
        self.assertLessEqual(result["best_score"], 100)
        self.assertEqual(len(result["candidate"]["heatmap"]), 21 * 21)

    def test_rejects_invalid_wall_segments(self):
        with self.assertRaises(SimulationError):
            simulate_coverage(
                points=[],
                current_position=None,
                candidate_position={"x_percent": 50, "y_percent": 50},
                width=100,
                height=100,
                walls=[{"x1_percent": -1}],
            )

    def test_rejects_non_string_objectives(self):
        with self.assertRaises(SimulationError):
            simulate_coverage(
                points=[],
                current_position=None,
                candidate_position={"x_percent": 50, "y_percent": 50},
                width=100,
                height=100,
                objective=[],
            )


class RouterSimulatorApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_database_path = database.DATABASE_PATH
        self.original_upload_folder = wifi_app.app.config["UPLOAD_FOLDER"]
        database.DATABASE_PATH = os.path.join(self.temp_dir.name, "simulator.sqlite")
        wifi_app.app.config["UPLOAD_FOLDER"] = os.path.join(
            self.temp_dir.name, "floorplans"
        )
        os.makedirs(wifi_app.app.config["UPLOAD_FOLDER"])
        database.initialize_database()
        database.initialize_mapping_tables()
        self.client = wifi_app.app.test_client()
        connection = database.get_db_connection()
        self.project_id = connection.execute(
            "INSERT INTO projects (project_name) VALUES (?)",
            ("Simulator test",),
        ).lastrowid
        self.first_floor_id = self._create_floor(
            connection, "Ground", "ground.png", 200, 100
        )
        self.second_floor_id = self._create_floor(
            connection, "Upper", "upper.png", 400, 200
        )
        connection.execute(
            "INSERT INTO map_points "
            "(project_id, floor_plan_id, location_name, x_percent, y_percent) "
            "VALUES (?, ?, ?, ?, ?)",
            (self.project_id, self.second_floor_id, "Upper Office", 30, 40),
        )
        point_id = connection.execute(
            "SELECT id FROM map_points WHERE floor_plan_id = ?",
            (self.second_floor_id,),
        ).fetchone()["id"]
        connection.execute(
            "INSERT INTO wifi_readings "
            "(project_id, floor_plan_id, map_point_id, location_name, signal_strength) "
            "VALUES (?, ?, ?, ?, ?)",
            (self.project_id, self.second_floor_id, point_id, "Upper Office", 62),
        )
        connection.commit()
        connection.close()

    def _create_floor(self, connection, name, filename, width, height):
        floor_id = connection.execute(
            "INSERT INTO floor_plans (project_id, floor_name, filename) "
            "VALUES (?, ?, ?)",
            (self.project_id, name, filename),
        ).lastrowid
        Image.new("RGB", (width, height), color="white").save(
            os.path.join(wifi_app.app.config["UPLOAD_FOLDER"], filename)
        )
        return floor_id

    def tearDown(self):
        database.DATABASE_PATH = self.original_database_path
        wifi_app.app.config["UPLOAD_FOLDER"] = self.original_upload_folder
        self.temp_dir.cleanup()

    def test_simulation_uses_selected_floor_and_returns_best_heatmap(self):
        response = self.client.post(
            "/api/router-simulator/simulate",
            json={
                "floor_id": self.second_floor_id,
                "candidate_position": {"x_percent": 50, "y_percent": 50},
                "objective": "average",
                "walls": [],
                "find_best": True,
            },
        )
        self.assertEqual(response.status_code, 200)
        result = response.get_json()
        self.assertEqual(result["floor_id"], self.second_floor_id)
        self.assertEqual(result["floor_name"], "Upper")
        self.assertEqual(result["model"]["data_source"], "default distance-only estimate")
        self.assertIsNone(result["current"])
        self.assertEqual(len(result["candidate"]["heatmap"]), 21 * 21)
        self.assertEqual(result["candidate"]["position"], result["best_position"])

    def test_current_router_position_is_saved_to_selected_floor(self):
        response = self.client.post(
            "/api/router-position",
            json={
                "floor_id": self.second_floor_id,
                "x_percent": 28,
                "y_percent": 34,
            },
        )
        self.assertEqual(response.status_code, 200)
        floorplan = self.client.get(
            f"/api/floorplan?floor_id={self.second_floor_id}"
        ).get_json()
        self.assertEqual(floorplan["router_position"]["x_percent"], 28.0)
        self.assertEqual(floorplan["router_position"]["y_percent"], 34.0)
        simulation = self.client.post(
            "/api/router-simulator/simulate",
            json={
                "floor_id": self.second_floor_id,
                "candidate_position": {"x_percent": 50, "y_percent": 50},
                "walls": [],
            },
        )
        self.assertEqual(simulation.status_code, 200)
        result = simulation.get_json()
        self.assertIsNotNone(result["current"])
        self.assertEqual(
            result["model"]["data_source"],
            "calibrated from saved Wi-Fi readings",
        )


if __name__ == "__main__":
    unittest.main()
