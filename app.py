
from flask import Flask, render_template, jsonify
from database.db import initialize_database, get_db_connection

app = Flask(__name__)

# Initialize database
initialize_database()


# Dashboard
@app.route("/")
def home():
    return render_template("dashboard.html")


# Wi-Fi Scanner
@app.route("/wifi-scanner")
def wifi_scanner():
    return render_template("wifi_scanner.html")


# Coverage Mapping
@app.route("/coverage-mapping")
def coverage_mapping():
    return render_template("coverage_mapping.html")


# Network Diagnostics
@app.route("/diagnostics")
def diagnostics():
    return render_template("diagnostics.html")


# Root-Cause Analysis
@app.route("/diagnosis")
def diagnosis():
    return render_template("diagnosis.html")


# Historical Performance
@app.route("/history")
def history():
    return render_template("history.html")


# Reports
@app.route("/reports")
def reports():
    return render_template("reports.html")


# Application and Database Status API
@app.route("/api/status")
def system_status():

    connection = get_db_connection()

    project_count = connection.execute(
        "SELECT COUNT(*) FROM projects"
    ).fetchone()[0]

    reading_count = connection.execute(
        "SELECT COUNT(*) FROM wifi_readings"
    ).fetchone()[0]

    connection.close()

    return jsonify({
        "application": "Smart Wi-Fi Diagnosis System",
        "status": "Running",
        "database": "Connected",
        "total_projects": project_count,
        "total_readings": reading_count
    })


if __name__ == "__main__":
    app.run(debug=True)
