
import sqlite3
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DATABASE_PATH = os.path.join(
    BASE_DIR, "instance", "wifi_database.db"
)

SCHEMA_PATH = os.path.join(
    BASE_DIR, "database", "schema.sql"
)


def get_db_connection():
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database():
    os.makedirs(os.path.dirname(DATABASE_PATH), exist_ok=True)

    connection = get_db_connection()

    with open(SCHEMA_PATH, "r", encoding="utf-8") as file:
        connection.executescript(file.read())

    connection.commit()
    connection.close()

    print("Database initialized successfully!")

def initialize_mapping_tables():

    connection = get_db_connection()

    connection.execute("""
        CREATE TABLE IF NOT EXISTS floor_plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            floor_name TEXT NOT NULL DEFAULT 'Floor',
            filename TEXT NOT NULL,
            original_filename TEXT,
            uploaded_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (project_id) REFERENCES projects(id)
        )
    """)

    floor_plan_columns = {
        column[1]
        for column in connection.execute(
            "PRAGMA table_info(floor_plans)"
        ).fetchall()
    }
    if "floor_name" not in floor_plan_columns:
        connection.execute(
            "ALTER TABLE floor_plans ADD COLUMN floor_name TEXT NOT NULL DEFAULT 'Floor'"
        )
        connection.execute(
            "UPDATE floor_plans SET floor_name = 'Floor ' || id"
        )

    connection.execute("""
        CREATE TABLE IF NOT EXISTS map_points (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            floor_plan_id INTEGER NOT NULL,
            location_name TEXT NOT NULL,
            x_percent REAL NOT NULL,
            y_percent REAL NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (project_id) REFERENCES projects(id),
            FOREIGN KEY (floor_plan_id) REFERENCES floor_plans(id)
        )
    """)

    connection.execute("""
        CREATE TABLE IF NOT EXISTS router_positions (
            floor_plan_id INTEGER PRIMARY KEY,
            project_id INTEGER NOT NULL,
            x_percent REAL NOT NULL CHECK (x_percent >= 0 AND x_percent <= 100),
            y_percent REAL NOT NULL CHECK (y_percent >= 0 AND y_percent <= 100),
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (project_id) REFERENCES projects(id),
            FOREIGN KEY (floor_plan_id) REFERENCES floor_plans(id)
        )
    """)

    connection.execute("""
        CREATE TABLE IF NOT EXISTS router_recommendations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            floor_plan_id INTEGER NOT NULL,
            recommendation_type TEXT NOT NULL
                CHECK (recommendation_type IN ('relocation', 'access_point')),
            recommended_x_percent REAL NOT NULL
                CHECK (recommended_x_percent >= 0 AND recommended_x_percent <= 100),
            recommended_y_percent REAL NOT NULL
                CHECK (recommended_y_percent >= 0 AND recommended_y_percent <= 100),
            coverage_score REAL NOT NULL
                CHECK (coverage_score >= 0 AND coverage_score <= 100),
            details TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (project_id) REFERENCES projects(id),
            FOREIGN KEY (floor_plan_id) REFERENCES floor_plans(id)
        )
    """)

    # Add map_point_id to existing wifi_readings table
    columns = connection.execute(
        "PRAGMA table_info(wifi_readings)"
    ).fetchall()

    column_names = [column[1] for column in columns]

    if "map_point_id" not in column_names:

        connection.execute("""
            ALTER TABLE wifi_readings
            ADD COLUMN map_point_id INTEGER
        """)

    if "floor_plan_id" not in column_names:
        connection.execute(
            "ALTER TABLE wifi_readings ADD COLUMN floor_plan_id INTEGER"
        )
    connection.execute("""
        UPDATE wifi_readings
        SET floor_plan_id = (
            SELECT floor_plan_id FROM map_points
            WHERE map_points.id = wifi_readings.map_point_id
        )
        WHERE floor_plan_id IS NULL AND map_point_id IS NOT NULL
    """)

    connection.execute("""
        CREATE TABLE IF NOT EXISTS diagnostic_tests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER,
            floor_plan_id INTEGER,
            map_point_id INTEGER,
            test_type TEXT NOT NULL,
            test_status TEXT,
            test_value TEXT,
            test_details TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (project_id) REFERENCES projects(id)
        )
    """)

    diagnostic_columns = {
        column[1]
        for column in connection.execute(
            "PRAGMA table_info(diagnostic_tests)"
        ).fetchall()
    }
    for column_name, column_type in (
        ("floor_plan_id", "INTEGER"),
        ("map_point_id", "INTEGER"),
        ("test_status", "TEXT"),
        ("test_value", "TEXT"),
        ("test_details", "TEXT"),
    ):
        if column_name not in diagnostic_columns:
            connection.execute(
                f"ALTER TABLE diagnostic_tests ADD COLUMN {column_name} {column_type}"
            )
    connection.execute("""
        UPDATE diagnostic_tests
        SET floor_plan_id = (
            SELECT floor_plan_id FROM map_points
            WHERE map_points.id = diagnostic_tests.map_point_id
        )
        WHERE floor_plan_id IS NULL AND map_point_id IS NOT NULL
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_floor_plans_project
        ON floor_plans(project_id, id)
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_wifi_readings_floor
        ON wifi_readings(floor_plan_id, id)
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_diagnostic_tests_floor
        ON diagnostic_tests(floor_plan_id, id)
    """)
    channel_network_columns = {
        column[1]
        for column in connection.execute(
            "PRAGMA table_info(wifi_channel_scan_networks)"
        ).fetchall()
    }
    if "is_current" not in channel_network_columns:
        connection.execute(
            "ALTER TABLE wifi_channel_scan_networks "
            "ADD COLUMN is_current INTEGER NOT NULL DEFAULT 0"
        )
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_wifi_channel_scans_project
        ON wifi_channel_scans(project_id, id)
    """)
    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_wifi_channel_scan_networks_scan
        ON wifi_channel_scan_networks(scan_id, id)
    """)
    connection.commit()
    connection.close()
