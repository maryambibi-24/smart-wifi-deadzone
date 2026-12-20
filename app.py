import os
import json
import math
import sqlite3
import uuid

from flask import (
    Flask,
    render_template,
    jsonify,
    request,
    send_from_directory
)

from werkzeug.utils import secure_filename
from PIL import Image, UnidentifiedImageError

from database.db import (
    initialize_database,
    initialize_mapping_tables,
    get_db_connection
)

from modules.wifi_scanner import scan_nearby_networks, scan_wifi
from modules.channel_analyzer import analyze_channels
from modules.heatmap_generator import (
    generate_idw_heatmap,
    get_signal_category
)
from modules.network_diagnostics import (
    check_gateway,
    check_internet,
    measure_latency,
    measure_packet_loss,
    test_dns,
)
from modules.performance_comparison import (
    build_performance_snapshot,
    compare_performance_snapshots,
)
from modules.router_recommendations import (
    RecommendationError,
    recommend_positions,
)
from modules.router_simulator import SimulationError, simulate_coverage
app = Flask(__name__)
# PHASE 4: FLOOR PLAN UPLOAD CONFIGURATION

app.config["UPLOAD_FOLDER"] = os.path.join(
    app.root_path, "uploads", "floorplans"
)

app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024  # 10 MB

# Create the upload folder automatically if it does not exist
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

# Allowed floor plan image formats
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg"}


def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )

def get_or_create_project():

    connection = get_db_connection()

    project = connection.execute(
        "SELECT id FROM projects ORDER BY id LIMIT 1"
    ).fetchone()

    if project:
        project_id = project[0]

    else:

        cursor = connection.execute("""
            INSERT INTO projects (project_name, building_name)
            VALUES (?, ?)
        """, ("My Wi-Fi Survey", "My Building"))

        project_id = cursor.lastrowid

        connection.commit()

    connection.close()

    return project_id


def resolve_floor_id(connection, project_id, requested_id=None):
    if requested_id in (None, ""):
        floor = connection.execute(
            "SELECT id FROM floor_plans WHERE project_id = ? ORDER BY id DESC LIMIT 1",
            (project_id,),
        ).fetchone()
        return floor["id"] if floor else None

    try:
        floor_id = int(requested_id)
    except (TypeError, ValueError):
        raise ValueError("Invalid floor selection.") from None
    floor = connection.execute(
        "SELECT id FROM floor_plans WHERE id = ? AND project_id = ?",
        (floor_id, project_id),
    ).fetchone()
    if not floor:
        raise ValueError("Selected floor was not found in this project.")
    return floor_id


@app.route("/uploads/floorplans/<filename>")
def uploaded_floorplan(filename):

    return send_from_directory(
        app.config["UPLOAD_FOLDER"],
        filename
    )


@app.route("/api/floorplan/upload", methods=["POST"])
def upload_floorplan():

    if "floorplan" not in request.files:

        return jsonify({
            "success": False,
            "message": "No floor plan selected."
        }), 400

    file = request.files["floorplan"]

    if file.filename == "":

        return jsonify({
            "success": False,
            "message": "Please select an image."
        }), 400

    if not allowed_file(file.filename):

        return jsonify({
            "success": False,
            "message": "Only PNG, JPG and JPEG images are allowed."
        }), 400

    original_filename = secure_filename(file.filename)

    extension = original_filename.rsplit(".", 1)[1].lower()

    unique_filename = f"{uuid.uuid4().hex}.{extension}"

    project_id = get_or_create_project()
    requested_floor_id = request.form.get("floor_id")
    floor_name = request.form.get("floor_name", "").strip()
    if len(floor_name) > 100:
        return jsonify({
            "success": False,
            "message": "Floor name must be 100 characters or fewer."
        }), 400

    save_path = os.path.join(
        app.config["UPLOAD_FOLDER"],
        unique_filename
    )

    connection = get_db_connection()

    try:

        file.save(save_path)

        if requested_floor_id:
            floor_id = resolve_floor_id(
                connection, project_id, requested_floor_id
            )
            previous = connection.execute(
                "SELECT filename FROM floor_plans WHERE id = ?",
                (floor_id,),
            ).fetchone()
            connection.execute("""
                UPDATE floor_plans
                SET filename = ?, original_filename = ?,
                    uploaded_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (unique_filename, original_filename, floor_id))
            old_filename = previous["filename"]
        else:
            if not floor_name:
                floor_count = connection.execute(
                    "SELECT COUNT(*) FROM floor_plans WHERE project_id = ?",
                    (project_id,),
                ).fetchone()[0]
                floor_name = f"Floor {floor_count + 1}"
            cursor = connection.execute("""
                INSERT INTO floor_plans
                (project_id, floor_name, filename, original_filename)
                VALUES (?, ?, ?, ?)
            """, (
                project_id,
                floor_name,
                unique_filename,
                original_filename
            ))
            floor_id = cursor.lastrowid
            old_filename = None

        connection.commit()
        if old_filename and old_filename != unique_filename:
            old_path = os.path.join(app.config["UPLOAD_FOLDER"], old_filename)
            if os.path.exists(old_path):
                os.remove(old_path)

        return jsonify({
            "success": True,
            "message": "Floor plan uploaded successfully.",
            "floor_id": floor_id,
            "floor_plan_id": floor_id,
            "floor_name": floor_name or connection.execute(
                "SELECT floor_name FROM floor_plans WHERE id = ?",
                (floor_id,),
            ).fetchone()["floor_name"],
            "filename": original_filename,
            "image_url": f"/uploads/floorplans/{unique_filename}"
        })

    except ValueError as error:
        connection.rollback()
        if os.path.exists(save_path):
            os.remove(save_path)
        return jsonify({"success": False, "message": str(error)}), 400
    except Exception as error:

        connection.rollback()

        if os.path.exists(save_path):
            os.remove(save_path)

        return jsonify({
            "success": False,
            "message": str(error)
        }), 500

    finally:

        connection.close()

# Initialize database
initialize_database()


initialize_mapping_tables()


@app.route("/api/floors", methods=["GET", "POST"])
def manage_floors():
    project_id = get_or_create_project()
    connection = get_db_connection()
    try:
        if request.method == "GET":
            floors = connection.execute("""
                SELECT fp.id, fp.floor_name, fp.filename, fp.original_filename,
                    fp.uploaded_at, COUNT(DISTINCT mp.id) AS location_count,
                    COUNT(DISTINCT wr.id) AS measurement_count
                FROM floor_plans fp
                LEFT JOIN map_points mp ON mp.floor_plan_id = fp.id
                LEFT JOIN wifi_readings wr ON wr.floor_plan_id = fp.id
                WHERE fp.project_id = ?
                GROUP BY fp.id
                ORDER BY fp.id
            """, (project_id,)).fetchall()
            return jsonify({
                "success": True,
                "floors": [dict(floor) for floor in floors],
            })

        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({
                "success": False,
                "message": "A JSON object with a floor_name is required.",
            }), 400
        floor_name = data.get("floor_name")
        if isinstance(floor_name, str):
            floor_name = floor_name.strip()
        else:
            floor_name = ""
        if not floor_name or len(floor_name) > 100:
            return jsonify({
                "success": False,
                "message": "Enter a floor name of 1 to 100 characters.",
            }), 400
        duplicate = connection.execute(
            "SELECT 1 FROM floor_plans WHERE project_id = ? "
            "AND lower(floor_name) = lower(?)",
            (project_id, floor_name),
        ).fetchone()
        if duplicate:
            return jsonify({
                "success": False,
                "message": "A floor with that name already exists.",
            }), 409
        cursor = connection.execute(
            "INSERT INTO floor_plans (project_id, floor_name, filename) "
            "VALUES (?, ?, '')",
            (project_id, floor_name),
        )
        connection.commit()
        return jsonify({
            "success": True,
            "floor": {
                "id": cursor.lastrowid,
                "floor_name": floor_name,
                "filename": None,
            },
        }), 201
    finally:
        connection.close()


@app.route("/api/floors/<int:floor_id>", methods=["PATCH", "DELETE"])
def manage_floor(floor_id):
    project_id = get_or_create_project()
    connection = get_db_connection()
    try:
        floor = connection.execute(
            "SELECT id, floor_name, filename FROM floor_plans "
            "WHERE id = ? AND project_id = ?",
            (floor_id, project_id),
        ).fetchone()
        if not floor:
            return jsonify({
                "success": False,
                "message": "Floor not found in this project.",
            }), 404

        if request.method == "PATCH":
            data = request.get_json(silent=True)
            if not isinstance(data, dict):
                return jsonify({
                    "success": False,
                    "message": "A JSON object with a floor_name is required.",
                }), 400
            floor_name = data.get("floor_name")
            if isinstance(floor_name, str):
                floor_name = floor_name.strip()
            else:
                floor_name = ""
            if not floor_name or len(floor_name) > 100:
                return jsonify({
                    "success": False,
                    "message": "Enter a floor name of 1 to 100 characters.",
                }), 400
            duplicate = connection.execute(
                "SELECT 1 FROM floor_plans WHERE project_id = ? AND id != ? "
                "AND lower(floor_name) = lower(?)",
                (project_id, floor_id, floor_name),
            ).fetchone()
            if duplicate:
                return jsonify({
                    "success": False,
                    "message": "A floor with that name already exists.",
                }), 409
            connection.execute(
                "UPDATE floor_plans SET floor_name = ? WHERE id = ?",
                (floor_name, floor_id),
            )
            connection.commit()
            return jsonify({"success": True, "floor_name": floor_name})

        connection.execute(
            "DELETE FROM wifi_readings WHERE floor_plan_id = ?", (floor_id,)
        )
        connection.execute(
            "DELETE FROM diagnostic_tests WHERE floor_plan_id = ?", (floor_id,)
        )
        connection.execute(
            "DELETE FROM map_points WHERE floor_plan_id = ?", (floor_id,)
        )
        connection.execute(
            "DELETE FROM router_positions WHERE floor_plan_id = ?", (floor_id,)
        )
        connection.execute(
            "DELETE FROM router_recommendations WHERE floor_plan_id = ?",
            (floor_id,),
        )
        connection.execute(
            "DELETE FROM network_performance_comparisons WHERE floor_plan_id = ?",
            (floor_id,),
        )
        connection.execute(
            "DELETE FROM floor_plans WHERE id = ?", (floor_id,)
        )
        connection.commit()
        image_path = os.path.join(app.config["UPLOAD_FOLDER"], floor["filename"])
        if os.path.isfile(image_path):
            os.remove(image_path)
        return jsonify({"success": True})
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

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


@app.route("/router-recommendation")
def router_recommendation():
    return render_template("router_recommendation.html")


@app.route("/performance-comparison")
def performance_comparison():
    return render_template("performance_comparison.html")


@app.route("/router-simulator")
def router_simulator():
    return render_template("router_simulator.html")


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


@app.route("/api/dashboard/summary")
def dashboard_summary():
    project_id = get_or_create_project()
    connection = get_db_connection()
    try:
        floor_id = resolve_floor_id(
            connection, project_id, request.args.get("floor_id")
        )
        if floor_id is None:
            return jsonify({
                "success": True,
                "signal": None,
                "location_count": 0,
                "weak_count": 0,
                "diagnostic_count": 0,
                "health": "Not Tested",
                "activity": [],
            })
        latest_signal = connection.execute(
            "SELECT signal_strength FROM wifi_readings "
            "WHERE project_id = ? AND floor_plan_id = ? "
            "AND signal_strength IS NOT NULL "
            "ORDER BY id DESC LIMIT 1",
            (project_id, floor_id),
        ).fetchone()
        location_count = connection.execute(
            "SELECT COUNT(*) FROM map_points "
            "WHERE project_id = ? AND floor_plan_id = ?",
            (project_id, floor_id),
        ).fetchone()[0]
        weak_count = connection.execute(
            "SELECT COUNT(*) FROM wifi_readings "
            "WHERE project_id = ? AND floor_plan_id = ? "
            "AND signal_strength IS NOT NULL "
            "AND signal_strength < 40",
            (project_id, floor_id),
        ).fetchone()[0]
        diagnostic_count = connection.execute(
            "SELECT COUNT(*) FROM diagnostic_tests "
            "WHERE project_id = ? AND floor_plan_id = ?",
            (project_id, floor_id),
        ).fetchone()[0]
        latest_activity = connection.execute(
            "SELECT location_name, signal_strength, created_at "
            "FROM wifi_readings WHERE project_id = ? AND floor_plan_id = ? "
            "ORDER BY id DESC LIMIT 5",
            (project_id, floor_id),
        ).fetchall()

        activity = [
            {
                "title": row["location_name"],
                "detail": f"Signal strength: {row['signal_strength']}%",
                "created_at": row["created_at"],
            }
            for row in latest_activity
        ]
        signal = latest_signal["signal_strength"] if latest_signal else None
        if signal is None:
            health = "Not Tested"
        elif signal >= 70:
            health = "Excellent"
        elif signal >= 40:
            health = "Needs Attention"
        else:
            health = "Critical"

        return jsonify({
            "success": True,
            "signal": signal,
            "location_count": location_count,
            "weak_count": weak_count,
            "diagnostic_count": diagnostic_count,
            "health": health,
            "activity": activity,
        })
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    finally:
        connection.close()


@app.route("/api/diagnostics/run", methods=["POST"])
def run_diagnostics():
    data = request.get_json(silent=True) or {}
    map_point_id = data.get("map_point_id")
    project_id = get_or_create_project()
    connection = get_db_connection()
    try:
        floor_id = None
        if map_point_id:
            try:
                map_point_id = int(map_point_id)
            except (TypeError, ValueError):
                return jsonify({"success": False, "message": "Invalid location."}), 400
            location = connection.execute(
                "SELECT id, location_name, floor_plan_id FROM map_points "
                "WHERE id = ? AND project_id = ?",
                (map_point_id, project_id),
            ).fetchone()
            if not location:
                return jsonify({"success": False, "message": "Location not found."}), 404
            floor_id = location["floor_plan_id"]

        requested_floor = data.get("floor_id")
        if requested_floor not in (None, ""):
            floor_id = resolve_floor_id(
                connection, project_id, requested_floor
            )
        elif floor_id is None:
            floor_id = resolve_floor_id(connection, project_id)

        if map_point_id and location["floor_plan_id"] != floor_id:
            return jsonify({
                "success": False,
                "message": "Selected location does not belong to this floor.",
            }), 400

        results = [
            check_internet(),
            measure_latency(),
            measure_packet_loss(),
            test_dns(),
        ]
        for result in results:
            connection.execute(
                "INSERT INTO diagnostic_tests "
                "(project_id, floor_plan_id, map_point_id, test_type, "
                "test_status, test_value, test_details) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    project_id,
                    floor_id,
                    map_point_id or None,
                    result["test"],
                    result["status"],
                    result["value"],
                    result["details"],
                ),
            )
        connection.commit()
        return jsonify({"success": True, "results": results})
    except ValueError as error:
        connection.rollback()
        return jsonify({"success": False, "message": str(error)}), 400
    except Exception as error:
        connection.rollback()
        return jsonify({"success": False, "message": str(error)}), 500
    finally:
        connection.close()


def collect_performance_snapshot():
    wifi_scan = scan_wifi()
    diagnostics = {
        "gateway": check_gateway(),
        "internet": check_internet(),
        "latency": measure_latency(),
        "packet_loss": measure_packet_loss(),
        "dns": test_dns(),
    }
    return build_performance_snapshot(wifi_scan, diagnostics)


def load_performance_snapshot(connection, comparison_id, phase):
    row = connection.execute(
        "SELECT id, phase, signal_strength, average_latency_ms, "
        "packet_loss_percent, gateway_connected, internet_connected, "
        "dns_status, details_json, captured_at "
        "FROM network_performance_snapshots "
        "WHERE comparison_id = ? AND phase = ?",
        (comparison_id, phase),
    ).fetchone()
    if not row:
        return None

    snapshot = dict(row)
    snapshot["gateway_connected"] = (
        None if snapshot["gateway_connected"] is None
        else bool(snapshot["gateway_connected"])
    )
    snapshot["internet_connected"] = (
        None if snapshot["internet_connected"] is None
        else bool(snapshot["internet_connected"])
    )
    snapshot["details"] = json.loads(snapshot.pop("details_json"))
    return snapshot


def load_performance_comparison(connection, project_id, comparison_id):
    comparison = connection.execute(
        "SELECT c.id, c.floor_plan_id, c.title, c.created_at, fp.floor_name "
        "FROM network_performance_comparisons c "
        "JOIN floor_plans fp ON fp.id = c.floor_plan_id "
        "WHERE c.id = ? AND c.project_id = ?",
        (comparison_id, project_id),
    ).fetchone()
    if not comparison:
        return None

    baseline = load_performance_snapshot(connection, comparison_id, "baseline")
    after = load_performance_snapshot(connection, comparison_id, "after")
    return {
        "id": comparison["id"],
        "floor_id": comparison["floor_plan_id"],
        "floor_name": comparison["floor_name"],
        "title": comparison["title"],
        "created_at": comparison["created_at"],
        "baseline": baseline,
        "after": after,
        "differences": (
            compare_performance_snapshots(baseline, after)
            if baseline and after else None
        ),
    }


def insert_performance_snapshot(connection, comparison_id, phase, snapshot):
    connection.execute(
        "INSERT INTO network_performance_snapshots ("
        "comparison_id, phase, signal_strength, average_latency_ms, "
        "packet_loss_percent, gateway_connected, internet_connected, "
        "dns_status, details_json"
        ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            comparison_id,
            phase,
            snapshot["signal_strength"],
            snapshot["average_latency_ms"],
            snapshot["packet_loss_percent"],
            (
                None if snapshot["gateway_connected"] is None
                else int(snapshot["gateway_connected"])
            ),
            (
                None if snapshot["internet_connected"] is None
                else int(snapshot["internet_connected"])
            ),
            snapshot["dns_status"],
            json.dumps(snapshot["details"], ensure_ascii=False, allow_nan=False),
        ),
    )


@app.route("/api/performance-comparisons/baseline", methods=["POST"])
def save_performance_baseline():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "message": "A JSON object is required.",
        }), 400

    title = data.get("title", "")
    if not isinstance(title, str) or len(title.strip()) > 100:
        return jsonify({
            "success": False,
            "message": "Comparison name must be 100 characters or fewer.",
        }), 400

    project_id = get_or_create_project()
    connection = get_db_connection()
    try:
        try:
            floor_id = resolve_floor_id(
                connection, project_id, data.get("floor_id")
            )
        except ValueError as error:
            return jsonify({"success": False, "message": str(error)}), 400
        if floor_id is None:
            return jsonify({
                "success": False,
                "message": "Create a floor before saving a performance baseline.",
            }), 400
        floor = connection.execute(
            "SELECT floor_name FROM floor_plans "
            "WHERE id = ? AND project_id = ?",
            (floor_id, project_id),
        ).fetchone()
        if not floor:
            return jsonify({
                "success": False,
                "message": "Selected floor was not found in this project.",
            }), 404

        snapshot = collect_performance_snapshot()
        comparison_title = title.strip() or (
            f"{floor['floor_name']} performance comparison"
        )
        cursor = connection.execute(
            "INSERT INTO network_performance_comparisons "
            "(project_id, floor_plan_id, title) VALUES (?, ?, ?)",
            (project_id, floor_id, comparison_title),
        )
        comparison_id = cursor.lastrowid
        insert_performance_snapshot(
            connection, comparison_id, "baseline", snapshot
        )
        connection.commit()
        return jsonify({
            "success": True,
            "comparison": load_performance_comparison(
                connection, project_id, comparison_id
            ),
            "message": "Baseline measurements saved.",
        }), 201
    except Exception as error:
        connection.rollback()
        return jsonify({
            "success": False,
            "message": f"Unable to save performance baseline: {error}",
        }), 500
    finally:
        connection.close()


@app.route(
    "/api/performance-comparisons/<int:comparison_id>/after",
    methods=["POST"],
)
def save_performance_after(comparison_id):
    project_id = get_or_create_project()
    connection = get_db_connection()
    try:
        comparison = connection.execute(
            "SELECT id FROM network_performance_comparisons "
            "WHERE id = ? AND project_id = ?",
            (comparison_id, project_id),
        ).fetchone()
        if not comparison:
            return jsonify({
                "success": False,
                "message": "Performance comparison was not found.",
            }), 404
        existing_after = connection.execute(
            "SELECT 1 FROM network_performance_snapshots "
            "WHERE comparison_id = ? AND phase = 'after'",
            (comparison_id,),
        ).fetchone()
        if existing_after:
            return jsonify({
                "success": False,
                "message": "An after-improvement scan is already saved for this comparison.",
            }), 409

        snapshot = collect_performance_snapshot()
        insert_performance_snapshot(
            connection, comparison_id, "after", snapshot
        )
        connection.commit()
        return jsonify({
            "success": True,
            "comparison": load_performance_comparison(
                connection, project_id, comparison_id
            ),
            "message": "After-improvement measurements saved.",
        })
    except sqlite3.IntegrityError:
        connection.rollback()
        return jsonify({
            "success": False,
            "message": "An after-improvement scan is already saved for this comparison.",
        }), 409
    except Exception as error:
        connection.rollback()
        return jsonify({
            "success": False,
            "message": f"Unable to save after-improvement measurements: {error}",
        }), 500
    finally:
        connection.close()


@app.route("/api/performance-comparisons")
def performance_comparison_history():
    project_id = get_or_create_project()
    connection = get_db_connection()
    try:
        requested_floor_id = request.args.get("floor_id")
        try:
            floor_id = (
                resolve_floor_id(connection, project_id, requested_floor_id)
                if requested_floor_id not in (None, "")
                else None
            )
        except ValueError as error:
            return jsonify({"success": False, "message": str(error)}), 400

        query = (
            "SELECT id FROM network_performance_comparisons "
            "WHERE project_id = ?"
        )
        parameters = [project_id]
        if floor_id is not None:
            query += " AND floor_plan_id = ?"
            parameters.append(floor_id)
        query += " ORDER BY id DESC LIMIT 50"
        rows = connection.execute(query, parameters).fetchall()
        history = [
            load_performance_comparison(
                connection, project_id, row["id"]
            )
            for row in rows
        ]
        return jsonify({"success": True, "comparisons": history})
    finally:
        connection.close()


@app.route("/api/diagnostics/history")
def diagnostic_history():
    project_id = get_or_create_project()
    connection = get_db_connection()
    try:
        floor_id = resolve_floor_id(
            connection, project_id, request.args.get("floor_id")
        )
        if floor_id is None:
            return jsonify({"success": True, "history": []})
        rows = connection.execute(
            "SELECT dt.id, dt.test_type, dt.test_status, dt.test_value, "
            "dt.test_details, dt.created_at, mp.location_name "
            "FROM diagnostic_tests dt "
            "LEFT JOIN map_points mp ON mp.id = dt.map_point_id "
            "WHERE dt.project_id = ? AND dt.floor_plan_id = ? "
            "ORDER BY dt.id DESC LIMIT 100",
            (project_id, floor_id),
        ).fetchall()
        return jsonify({
            "success": True,
            "history": [dict(row) for row in rows],
        })
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    finally:
        connection.close()


@app.route("/api/diagnostics/locations")
def diagnostic_locations():
    project_id = get_or_create_project()
    connection = get_db_connection()
    try:
        floor_id = resolve_floor_id(
            connection, project_id, request.args.get("floor_id")
        )
        if floor_id is None:
            return jsonify({"success": True, "locations": []})
        rows = connection.execute(
            "SELECT id, location_name FROM map_points "
            "WHERE project_id = ? AND floor_plan_id = ? "
            "ORDER BY location_name",
            (project_id, floor_id),
        ).fetchall()
        return jsonify({"success": True, "locations": [dict(row) for row in rows]})
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    finally:
        connection.close()


@app.route("/api/history")
def performance_history():
    project_id = get_or_create_project()
    connection = get_db_connection()
    try:
        floor_id = resolve_floor_id(
            connection, project_id, request.args.get("floor_id")
        )
        if floor_id is None:
            return jsonify({
                "success": True,
                "readings": [],
                "diagnostics": [],
            })
        readings = connection.execute(
            "SELECT id, location_name, signal_strength, created_at "
            "FROM wifi_readings WHERE project_id = ? AND floor_plan_id = ? "
            "ORDER BY id DESC LIMIT 100",
            (project_id, floor_id),
        ).fetchall()
        diagnostics = connection.execute(
            "SELECT id, test_type, test_status, test_value, test_details, created_at "
            "FROM diagnostic_tests WHERE project_id = ? AND floor_plan_id = ? "
            "ORDER BY id DESC LIMIT 100",
            (project_id, floor_id),
        ).fetchall()
        return jsonify({
            "success": True,
            "readings": [dict(row) for row in readings],
            "diagnostics": [dict(row) for row in diagnostics],
        })
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    finally:
        connection.close()


@app.route("/api/diagnosis")
def diagnosis_summary():
    project_id = get_or_create_project()
    connection = get_db_connection()
    try:
        floor_id = resolve_floor_id(
            connection, project_id, request.args.get("floor_id")
        )
        if floor_id is None:
            return jsonify({
                "success": True,
                "status": "No analysis yet",
                "severity": "unknown",
                "summary": "Upload a floor plan and save coverage readings to begin analysis.",
                "average_signal": None,
                "weak_locations": 0,
                "failed_checks": 0,
            })
        weak = connection.execute(
            "SELECT COUNT(*) FROM wifi_readings "
            "WHERE project_id = ? AND floor_plan_id = ? "
            "AND signal_strength IS NOT NULL "
            "AND signal_strength < 40",
            (project_id, floor_id),
        ).fetchone()[0]
        readings = connection.execute(
            "SELECT AVG(signal_strength) FROM wifi_readings "
            "WHERE project_id = ? AND floor_plan_id = ? "
            "AND signal_strength IS NOT NULL",
            (project_id, floor_id),
        ).fetchone()[0]
        failed = connection.execute(
            "SELECT COUNT(*) FROM diagnostic_tests "
            "WHERE project_id = ? AND floor_plan_id = ? "
            "AND test_status = 'Failed'",
            (project_id, floor_id),
        ).fetchone()[0]
        average = round(readings, 1) if readings is not None else None
        if average is None:
            status = "No analysis yet"
            severity = "unknown"
            summary = "Scan the network and save coverage readings to begin analysis."
        elif average < 40 or failed > 0:
            status = "High risk"
            severity = "high"
            summary = "Weak signal coverage or failed connectivity checks may indicate dead zones or network instability."
        elif average < 70 or weak > 0:
            status = "Moderate risk"
            severity = "moderate"
            summary = "Coverage is inconsistent. Review weak locations and run network diagnostics."
        else:
            status = "Healthy"
            severity = "healthy"
            summary = "Current measurements indicate generally strong wireless coverage."
        return jsonify({
            "success": True,
            "status": status,
            "severity": severity,
            "summary": summary,
            "average_signal": average,
            "weak_locations": weak,
            "failed_checks": failed,
        })
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    finally:
        connection.close()


@app.route("/api/reports/summary")
def report_summary():
    project_id = get_or_create_project()
    connection = get_db_connection()
    try:
        floor_id = resolve_floor_id(
            connection, project_id, request.args.get("floor_id")
        )
        if floor_id is None:
            return jsonify({
                "success": True,
                "measurement_count": 0,
                "average_signal": None,
                "minimum_signal": None,
                "maximum_signal": None,
                "weak_count": 0,
                "diagnostic_count": 0,
            })
        readings = connection.execute(
            "SELECT COUNT(*), AVG(signal_strength), MIN(signal_strength), "
            "MAX(signal_strength) FROM wifi_readings "
            "WHERE project_id = ? AND floor_plan_id = ? "
            "AND signal_strength IS NOT NULL",
            (project_id, floor_id),
        ).fetchone()
        diagnostic_count = connection.execute(
            "SELECT COUNT(*) FROM diagnostic_tests "
            "WHERE project_id = ? AND floor_plan_id = ?",
            (project_id, floor_id),
        ).fetchone()[0]
        weak_count = connection.execute(
            "SELECT COUNT(*) FROM wifi_readings "
            "WHERE project_id = ? AND floor_plan_id = ? "
            "AND signal_strength < 40",
            (project_id, floor_id),
        ).fetchone()[0]
        return jsonify({
            "success": True,
            "measurement_count": readings[0],
            "average_signal": round(readings[1], 1) if readings[1] is not None else None,
            "minimum_signal": readings[2],
            "maximum_signal": readings[3],
            "weak_count": weak_count,
            "diagnostic_count": diagnostic_count,
        })
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    finally:
        connection.close()


@app.route("/api/wifi/scan")
def wifi_scan_api():

    result = scan_wifi()

    return jsonify(result)


@app.route("/api/wifi/interference/scan", methods=["POST"])
def scan_wifi_interference():
    scan_result = scan_nearby_networks()
    if not scan_result["success"]:
        return jsonify(scan_result), 503

    current_scan = scan_wifi()
    current_network = None
    if current_scan.get("success") and current_scan.get("connected"):
        try:
            current_channel = int(current_scan.get("channel"))
        except (TypeError, ValueError):
            current_channel = None
        frequency = current_scan.get("frequency", "")
        current_band = next(
            (
                band for band in ("2.4 GHz", "5 GHz", "6 GHz")
                if band in frequency
            ),
            "Unknown",
        )
        if current_channel is not None:
            current_network = {
                "ssid": current_scan.get("ssid", ""),
                "bssid": current_scan.get("bssid", ""),
                "channel": current_channel,
                "band": current_band,
            }

    analysis = analyze_channels(
        scan_result["networks"],
        current_network=current_network,
    )
    networks = analysis.pop("networks")
    project_id = get_or_create_project()
    connection = get_db_connection()
    try:
        cursor = connection.execute(
            "INSERT INTO wifi_channel_scans "
            "(project_id, network_count, analysis_json) VALUES (?, ?, ?)",
            (
                project_id,
                analysis["network_count"],
                json.dumps(analysis, ensure_ascii=False, allow_nan=False),
            ),
        )
        scan_id = cursor.lastrowid
        connection.executemany(
            "INSERT INTO wifi_channel_scan_networks "
            "(scan_id, ssid, bssid, signal_strength, channel, band, "
            "frequency_mhz, is_current) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    scan_id,
                    network["ssid"],
                    network["bssid"],
                    network["signal_strength"],
                    network["channel"],
                    network["band"],
                    network["frequency_mhz"],
                    int(network["is_current"]),
                )
                for network in networks
            ],
        )
        connection.commit()
        return jsonify({
            "success": True,
            "scan_id": scan_id,
            "created_at": connection.execute(
                "SELECT created_at FROM wifi_channel_scans WHERE id = ?",
                (scan_id,),
            ).fetchone()["created_at"],
            "analysis": analysis,
            "networks": networks,
        })
    except Exception as error:
        connection.rollback()
        return jsonify({
            "success": False,
            "message": f"Unable to save channel analysis: {error}",
        }), 500
    finally:
        connection.close()


@app.route("/api/wifi/interference/history", methods=["GET", "DELETE"])
def wifi_interference_history():
    project_id = get_or_create_project()
    connection = get_db_connection()
    try:
        if request.method == "DELETE":
            connection.execute(
                "DELETE FROM wifi_channel_scan_networks "
                "WHERE scan_id IN ("
                "SELECT id FROM wifi_channel_scans WHERE project_id = ?"
                ")",
                (project_id,),
            )
            deleted_scans = connection.execute(
                "DELETE FROM wifi_channel_scans WHERE project_id = ?",
                (project_id,),
            ).rowcount
            connection.commit()
            return jsonify({
                "success": True,
                "deleted_scans": deleted_scans,
            })

        scans = connection.execute(
            "SELECT id, network_count, analysis_json, created_at "
            "FROM wifi_channel_scans WHERE project_id = ? "
            "ORDER BY id DESC LIMIT 20",
            (project_id,),
        ).fetchall()
        history = []
        for scan in scans:
            networks = connection.execute(
                "SELECT ssid, bssid, signal_strength, channel, band, "
                "frequency_mhz, is_current "
                "FROM wifi_channel_scan_networks WHERE scan_id = ? "
                "ORDER BY band, channel, signal_strength DESC",
                (scan["id"],),
            ).fetchall()
            history.append({
                "scan_id": scan["id"],
                "network_count": scan["network_count"],
                "created_at": scan["created_at"],
                "analysis": json.loads(scan["analysis_json"]),
                "networks": [dict(network) for network in networks],
            })
        return jsonify({"success": True, "history": history})
    finally:
        connection.close()


@app.route("/api/floorplan", methods=["GET"])
def get_floorplan():

    project_id = get_or_create_project()

    connection = get_db_connection()

    try:
        floor_plan_id = resolve_floor_id(
            connection, project_id, request.args.get("floor_id")
        )
    except ValueError as error:
        connection.close()
        return jsonify({"success": False, "message": str(error)}), 400

    floor_plan = connection.execute(
        "SELECT * FROM floor_plans WHERE id = ? AND project_id = ?",
        (floor_plan_id, project_id),
    ).fetchone() if floor_plan_id else None

    if not floor_plan:

        connection.close()

        return jsonify({
            "success": True,
            "uploaded": False,
            "floor_id": None,
            "message": "No floor plan uploaded yet."
        })

    floor_plan_id = floor_plan["id"]
    filename = floor_plan["filename"]
    if not filename:
        connection.close()
        return jsonify({
            "success": True,
            "uploaded": False,
            "floor_id": floor_plan_id,
            "floor_name": floor_plan["floor_name"],
            "message": "Upload a floor plan image for this floor."
        })

    points = connection.execute("""
        SELECT
            mp.id,
            mp.location_name,
            mp.x_percent,
            mp.y_percent,
            mp.created_at,
            (
                SELECT wr.signal_strength
                FROM wifi_readings wr
                WHERE wr.map_point_id = mp.id
                ORDER BY wr.id DESC
                LIMIT 1
            ) AS signal_strength
        FROM map_points mp
        WHERE mp.floor_plan_id = ?
        ORDER BY mp.id DESC
    """, (floor_plan_id,)).fetchall()
    router_position = connection.execute("""
        SELECT x_percent, y_percent, updated_at
        FROM router_positions
        WHERE floor_plan_id = ? AND project_id = ?
    """, (floor_plan_id, project_id)).fetchone()

    result_points = []

    for point in points:

        result_points.append({
            "id": point["id"],
            "location_name": point["location_name"],
            "x_percent": point["x_percent"],
            "y_percent": point["y_percent"],
            "created_at": point["created_at"],
            "signal_strength": point["signal_strength"]
        })

    image_path = os.path.join(
        app.config["UPLOAD_FOLDER"],
        filename,
    )
    try:
        with Image.open(image_path) as image:
            image_width, image_height = image.size
    except (OSError, UnidentifiedImageError):
        image_width, image_height = None, None

    connection.close()

    return jsonify({
        "success": True,
        "uploaded": True,
        "floor_id": floor_plan_id,
        "floor_name": floor_plan["floor_name"],
        "floor_plan_id": floor_plan_id,
        "image_url": f"/uploads/floorplans/{filename}",
        "width": image_width,
        "height": image_height,
        "router_position": dict(router_position) if router_position else None,
        "points": result_points
    })


def get_router_recommendation_context(
    connection, project_id, requested_floor_id=None
):
    try:
        floor_plan_id = resolve_floor_id(
            connection, project_id, requested_floor_id
        )
    except ValueError as error:
        raise RecommendationError(str(error)) from error
    floor_plan = connection.execute(
        "SELECT id, floor_name, filename FROM floor_plans "
        "WHERE id = ? AND project_id = ?",
        (floor_plan_id, project_id),
    ).fetchone() if floor_plan_id else None
    if not floor_plan:
        raise RecommendationError("Upload a floor plan before requesting recommendations.")

    image_path = os.path.join(
        app.config["UPLOAD_FOLDER"],
        floor_plan["filename"],
    )
    try:
        with Image.open(image_path) as image:
            width, height = image.size
    except (OSError, UnidentifiedImageError) as error:
        raise RecommendationError(
            "The active floor plan image could not be read."
        ) from error

    rows = connection.execute("""
        SELECT
            mp.id,
            mp.location_name,
            mp.x_percent,
            mp.y_percent,
            (
                SELECT wr.signal_strength
                FROM wifi_readings wr
                WHERE wr.map_point_id = mp.id
                    AND wr.project_id = mp.project_id
                ORDER BY wr.id DESC
                LIMIT 1
            ) AS signal_strength
        FROM map_points mp
        WHERE mp.project_id = ? AND mp.floor_plan_id = ?
        ORDER BY mp.id
    """, (project_id, floor_plan["id"])).fetchall()
    points = [
        {
            "id": row["id"],
            "location_name": row["location_name"],
            "x_percent": float(row["x_percent"]),
            "y_percent": float(row["y_percent"]),
            "signal_strength": float(row["signal_strength"]),
        }
        for row in rows
        if row["signal_strength"] is not None
    ]
    router_position = connection.execute("""
        SELECT x_percent, y_percent
        FROM router_positions
        WHERE floor_plan_id = ? AND project_id = ?
    """, (floor_plan["id"], project_id)).fetchone()

    return {
        "floor_plan_id": floor_plan["id"],
        "floor_name": floor_plan["floor_name"],
        "filename": floor_plan["filename"],
        "width": width,
        "height": height,
        "points": points,
        "router_position": (
            {
                "x_percent": float(router_position["x_percent"]),
                "y_percent": float(router_position["y_percent"]),
            }
            if router_position else None
        ),
    }


def select_recommendation_points(connection, context, project_id, data):
    if "map_point_ids" not in data:
        return context["points"]

    requested_ids = data["map_point_ids"]
    if not isinstance(requested_ids, list) or not requested_ids:
        raise RecommendationError("map_point_ids must be a non-empty list.")

    point_ids = []
    for point_id in requested_ids:
        if isinstance(point_id, bool):
            raise RecommendationError("Invalid map point ID.")
        if isinstance(point_id, int):
            parsed_id = point_id
        elif isinstance(point_id, str) and point_id.isdecimal():
            parsed_id = int(point_id)
        else:
            raise RecommendationError("Invalid map point ID.") from None
        if parsed_id <= 0 or parsed_id in point_ids:
            raise RecommendationError("Invalid or duplicate map point ID.")
        point_ids.append(parsed_id)

    placeholders = ",".join("?" for _ in point_ids)
    rows = connection.execute(
        "SELECT id FROM map_points "
        "WHERE project_id = ? AND floor_plan_id = ? "
        f"AND id IN ({placeholders})",
        [project_id, context["floor_plan_id"], *point_ids],
    ).fetchall()
    valid_ids = {row["id"] for row in rows}
    if valid_ids != set(point_ids):
        raise RecommendationError(
            "One or more map point IDs do not belong to the active floor plan."
        )

    points = [
        point for point in context["points"]
        if point["id"] in valid_ids
    ]
    if len(points) != len(point_ids):
        raise RecommendationError(
            "One or more selected map points do not have a saved Wi-Fi reading."
        )
    return points


def calculate_router_recommendation(mode):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "message": "A JSON object is required.",
        }), 400
    connection = get_db_connection()
    try:
        project_id = get_or_create_project()
        context = get_router_recommendation_context(
            connection, project_id, data.get("floor_id")
        )
        points = select_recommendation_points(
            connection,
            context,
            project_id,
            data,
        )
        result = recommend_positions(
            points,
            context["router_position"],
            context["width"],
            context["height"],
            mode,
        )
        result.update({
            "success": True,
            "floor_plan_id": context["floor_plan_id"],
            "image_url": f"/uploads/floorplans/{context['filename']}",
            "floor_plan_dimensions": {
                "width": context["width"],
                "height": context["height"],
            },
            "current_router": context["router_position"],
        })
        return jsonify(result)
    except RecommendationError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except Exception as error:
        return jsonify({
            "success": False,
            "message": f"Unable to calculate recommendations: {error}",
        }), 500
    finally:
        connection.close()


@app.route("/api/router-position", methods=["POST"])
def save_router_position():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "message": "A JSON object is required.",
        }), 400
    try:
        x = data.get("x_percent")
        y = data.get("y_percent")
        if isinstance(x, bool) or isinstance(y, bool):
            raise ValueError
        x = float(x)
        y = float(y)
        if not math.isfinite(x) or not math.isfinite(y) or not (
            0 <= x <= 100 and 0 <= y <= 100
        ):
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({
            "success": False,
            "message": "Router coordinates must be numbers between 0 and 100.",
        }), 400

    project_id = get_or_create_project()
    connection = get_db_connection()
    try:
        context = get_router_recommendation_context(
            connection, project_id, data.get("floor_id")
        )
        connection.execute("""
            INSERT INTO router_positions
                (floor_plan_id, project_id, x_percent, y_percent, updated_at)
            VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(floor_plan_id) DO UPDATE SET
                project_id = excluded.project_id,
                x_percent = excluded.x_percent,
                y_percent = excluded.y_percent,
                updated_at = CURRENT_TIMESTAMP
        """, (
            context["floor_plan_id"],
            project_id,
            x,
            y,
        ))
        connection.commit()
        return jsonify({
            "success": True,
            "message": "Current router position saved.",
            "floor_id": context["floor_plan_id"],
            "router_position": {"x_percent": x, "y_percent": y},
        })
    except RecommendationError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except Exception as error:
        connection.rollback()
        return jsonify({
            "success": False,
            "message": f"Unable to save router position: {error}",
        }), 500
    finally:
        connection.close()


@app.route("/api/router-simulator/simulate", methods=["POST"])
def run_router_simulation():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "message": "A JSON object is required.",
        }), 400

    connection = get_db_connection()
    try:
        project_id = get_or_create_project()
        context = get_router_recommendation_context(
            connection, project_id, data.get("floor_id")
        )
        result = simulate_coverage(
            points=context["points"],
            current_position=context["router_position"],
            candidate_position=data.get("candidate_position"),
            width=context["width"],
            height=context["height"],
            objective=data.get("objective", "average"),
            walls=data.get("walls"),
            wall_attenuation=data.get("wall_attenuation", 10),
            find_best=data.get("find_best", False),
        )
        result.update({
            "success": True,
            "floor_id": context["floor_plan_id"],
            "floor_name": context["floor_name"],
        })
        return jsonify(result)
    except (RecommendationError, SimulationError) as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except Exception as error:
        return jsonify({
            "success": False,
            "message": f"Unable to simulate router coverage: {error}",
        }), 500
    finally:
        connection.close()


@app.route("/api/router-recommendations/relocation", methods=["POST"])
def recommend_router_relocation():
    return calculate_router_recommendation("relocation")


@app.route("/api/router-recommendations/access-point", methods=["POST"])
def recommend_access_point():
    return calculate_router_recommendation("access_point")


@app.route("/api/router-recommendations/save", methods=["POST"])
def save_router_recommendation():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "message": "A JSON object is required.",
        }), 400
    mode = data.get("recommendation_type")
    if not isinstance(mode, str) or mode not in {"relocation", "access_point"}:
        return jsonify({
            "success": False,
            "message": "Recommendation type must be relocation or access_point.",
        }), 400

    try:
        x = data.get("x_percent")
        y = data.get("y_percent")
        score = data.get("coverage_score")
        if any(isinstance(value, bool) for value in (x, y, score)):
            raise ValueError
        x, y, score = float(x), float(y), float(score)
        if not all(math.isfinite(value) for value in (x, y, score)):
            raise ValueError
        if not (0 <= x <= 100 and 0 <= y <= 100 and 0 <= score <= 100):
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({
            "success": False,
            "message": "Coordinates and coverage score must be valid percentages.",
        }), 400

    details = data.get("details")
    if not isinstance(details, dict):
        return jsonify({
            "success": False,
            "message": "Recommendation details are required.",
        }), 400
    try:
        details_json = json.dumps(details, allow_nan=False)
    except (TypeError, ValueError):
        return jsonify({
            "success": False,
            "message": "Recommendation details must be valid JSON data.",
        }), 400
    if len(details_json) > 50000:
        return jsonify({
            "success": False,
            "message": "Recommendation details are too large to save.",
        }), 400

    project_id = get_or_create_project()
    connection = get_db_connection()
    try:
        context = get_router_recommendation_context(
            connection, project_id, data.get("floor_id")
        )
        cursor = connection.execute("""
            INSERT INTO router_recommendations (
                project_id, floor_plan_id, recommendation_type,
                recommended_x_percent, recommended_y_percent,
                coverage_score, details
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            project_id,
            context["floor_plan_id"],
            mode,
            x,
            y,
            score,
            details_json,
        ))
        connection.commit()
        return jsonify({
            "success": True,
            "recommendation_id": cursor.lastrowid,
            "message": "Recommendation saved to history.",
        })
    except RecommendationError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except Exception as error:
        connection.rollback()
        return jsonify({
            "success": False,
            "message": f"Unable to save recommendation: {error}",
        }), 500
    finally:
        connection.close()


@app.route("/api/router-recommendations/history")
def router_recommendation_history():
    project_id = get_or_create_project()
    connection = get_db_connection()
    try:
        requested_floor_id = request.args.get("floor_id")
        try:
            floor_id = (
                resolve_floor_id(connection, project_id, requested_floor_id)
                if requested_floor_id not in (None, "")
                else None
            )
        except ValueError as error:
            return jsonify({"success": False, "message": str(error)}), 400
        floor_filter = "AND floor_plan_id = ?" if floor_id else ""
        parameters = (project_id, floor_id) if floor_id else (project_id,)
        rows = connection.execute("""
            SELECT id, floor_plan_id, recommendation_type,
                recommended_x_percent, recommended_y_percent,
                coverage_score, details, created_at
            FROM router_recommendations
            WHERE project_id = ?
        """ + floor_filter + """
            ORDER BY id DESC
            LIMIT 50
        """, parameters).fetchall()
        return jsonify({
            "success": True,
            "history": [dict(row) for row in rows],
        })
    finally:
        connection.close()

@app.route("/api/floorplan/add-point", methods=["POST"])
def add_map_point():

    data = request.get_json(silent=True) or {}

    location_name = data.get("location_name", "").strip()

    x = data.get("x_percent")
    y = data.get("y_percent")

    if not location_name:

        return jsonify({
            "success": False,
            "message": "Location name is required."
        }), 400

    if len(location_name) > 100:

        return jsonify({
            "success": False,
            "message": "Location name must be 100 characters or fewer."
        }), 400

    try:

        x = float(x)
        y = float(y)

    except (TypeError, ValueError):

        return jsonify({
            "success": False,
            "message": "Invalid location coordinates."
        }), 400

    if not (0 <= x <= 100 and 0 <= y <= 100):

        return jsonify({
            "success": False,
            "message": "Coordinates must be between 0 and 100."
        }), 400

    # Retrieve actual Wi-Fi information
    wifi_data = scan_wifi()

    if not wifi_data.get("success") or not wifi_data.get("connected"):

        return jsonify({
            "success": False,
            "message": wifi_data.get(
                "message",
                "Connect to Wi-Fi before saving a measurement."
            )
        }), 400

    try:

        signal = int(
            wifi_data["signal"].replace("%", "").strip()
        )

    except (ValueError, KeyError, AttributeError):

        return jsonify({
            "success": False,
            "message": "Could not retrieve a valid signal percentage."
        }), 400

    if not 0 <= signal <= 100:

        return jsonify({
            "success": False,
            "message": "Invalid signal measurement."
        }), 400

    project_id = get_or_create_project()

    connection = get_db_connection()

    try:

        try:
            floor_plan_id = resolve_floor_id(
                connection, project_id, data.get("floor_id")
            )
        except ValueError as error:
            return jsonify({"success": False, "message": str(error)}), 400

        if not floor_plan_id:

            return jsonify({
                "success": False,
                "message": "Upload a floor plan first."
            }), 400

        cursor = connection.execute("""
            INSERT INTO map_points
            (
                project_id,
                floor_plan_id,
                location_name,
                x_percent,
                y_percent
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            project_id,
            floor_plan_id,
            location_name,
            x,
            y
        ))

        point_id = cursor.lastrowid

        connection.execute("""
            INSERT INTO wifi_readings
            (
                project_id,
                floor_plan_id,
                location_name,
                signal_strength,
                created_at,
                map_point_id
            )
            VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP, ?)
        """, (
            project_id,
            floor_plan_id,
            location_name,
            signal,
            point_id
        ))

        connection.commit()

        return jsonify({
            "success": True,
            "message": "Location and Wi-Fi reading saved successfully.",
            "point": {
                "id": point_id,
                "location_name": location_name,
                "x_percent": x,
                "y_percent": y,
                "signal_strength": signal
            }
        })

    except Exception as error:

        connection.rollback()

        return jsonify({
            "success": False,
            "message": str(error)
        }), 500

    finally:

        connection.close()

@app.route("/api/heatmap", methods=["GET"])
def generate_heatmap():

    project_id = get_or_create_project()

    connection = get_db_connection()

    try:
        floor_id = resolve_floor_id(
            connection, project_id, request.args.get("floor_id")
        )
        if floor_id is None:
            return jsonify({
                "success": False,
                "message": "Create a floor and add measurements first.",
            }), 400
        rows = connection.execute("""
            SELECT
                mp.x_percent,
                mp.y_percent,
                wr.signal_strength
            FROM map_points mp
            JOIN wifi_readings wr
                ON wr.map_point_id = mp.id
            WHERE mp.project_id = ? AND mp.floor_plan_id = ?
            ORDER BY wr.id DESC
        """, (project_id, floor_id)).fetchall()

        # Keep only the latest reading for each map point
        latest_readings = {}

        for row in rows:
            key = (row["x_percent"], row["y_percent"])

            if key not in latest_readings:
                latest_readings[key] = {
                    "x_percent": row["x_percent"],
                    "y_percent": row["y_percent"],
                    "signal_strength": row["signal_strength"]
                }

        points = list(latest_readings.values())

        if len(points) < 2:
            return jsonify({
                "success": False,
                "message": "Please save measurements at at least two locations."
            }), 400

        heatmap = generate_idw_heatmap(
            points,
            grid_size=50,
            power=2
        )

        for cell in heatmap:
            cell["category"] = get_signal_category(
                cell["signal_strength"]
            )

        return jsonify({
            "success": True,
            "message": "Heatmap generated successfully.",
            "measurement_count": len(points),
            "floor_id": floor_id,
            "grid_size": 50,
            "heatmap": heatmap
        })

    except ValueError as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), 400

    except Exception as error:
        return jsonify({
            "success": False,
            "message": str(error)
        }), 500

    finally:
        connection.close()

if __name__ == "__main__":
    app.run(debug=True)