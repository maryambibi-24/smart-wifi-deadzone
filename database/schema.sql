
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_name TEXT NOT NULL,
    building_name TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS wifi_readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER,
    floor_plan_id INTEGER,
    location_name TEXT,
    signal_strength INTEGER,
    signal_dbm INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS diagnostic_tests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER,
    floor_plan_id INTEGER,
    map_point_id INTEGER,
    test_type TEXT NOT NULL,
    test_status TEXT,
    test_value TEXT,
    test_details TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS wifi_channel_scans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    network_count INTEGER NOT NULL DEFAULT 0,
    analysis_json TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS wifi_channel_scan_networks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scan_id INTEGER NOT NULL,
    ssid TEXT NOT NULL,
    bssid TEXT NOT NULL,
    signal_strength INTEGER,
    channel INTEGER,
    band TEXT NOT NULL,
    frequency_mhz INTEGER,
    is_current INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (scan_id) REFERENCES wifi_channel_scans(id) ON DELETE CASCADE
);

