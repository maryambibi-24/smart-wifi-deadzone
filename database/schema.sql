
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

CREATE TABLE IF NOT EXISTS network_performance_comparisons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    floor_plan_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (project_id) REFERENCES projects(id),
    FOREIGN KEY (floor_plan_id) REFERENCES floor_plans(id)
);

CREATE TABLE IF NOT EXISTS network_performance_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    comparison_id INTEGER NOT NULL,
    phase TEXT NOT NULL CHECK (phase IN ('baseline', 'after')),
    signal_strength REAL,
    average_latency_ms REAL,
    packet_loss_percent REAL,
    gateway_connected INTEGER
        CHECK (gateway_connected IS NULL OR gateway_connected IN (0, 1)),
    internet_connected INTEGER
        CHECK (internet_connected IS NULL OR internet_connected IN (0, 1)),
    dns_status TEXT,
    details_json TEXT NOT NULL DEFAULT '{}',
    captured_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (comparison_id, phase),
    FOREIGN KEY (comparison_id)
        REFERENCES network_performance_comparisons(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_performance_comparisons_floor
ON network_performance_comparisons(project_id, floor_plan_id, id);

CREATE INDEX IF NOT EXISTS idx_performance_snapshots_comparison
ON network_performance_snapshots(comparison_id, phase);

