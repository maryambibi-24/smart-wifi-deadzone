import os
import json
import math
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

from modules.wifi_scanner import scan_wifi
from modules.heatmap_generator import (
    generate_idw_heatmap,
    get_signal_category
)
from modules.network_diagnostics import (
    check_internet,
    measure_latency,
    measure_packet_loss,
    test_dns,
)
from modules.router_recommendations import (
    RecommendationError,
    recommend_positions,
)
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

    save_path = os.path.join(
        app.config["UPLOAD_FOLDER"],
        unique_filename
    )

    connection = get_db_connection()

    try:

        file.save(save_path)

        cursor = connection.execute("""
            INSERT INTO floor_plans
            (project_id, filename, original_filename)
            VALUES (?, ?, ?)
        """, (
            project_id,
            unique_filename,
            original_filename
        ))

        connection.commit()

        return jsonify({
            "success": True,
            "message": "Floor plan uploaded successfully.",
            "floor_plan_id": cursor.lastrowid,
            "filename": original_filename,
            "image_url": f"/uploads/floorplans/{unique_filename}"
        })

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
        latest_signal = connection.execute(
            "SELECT signal_strength FROM wifi_readings "
            "WHERE project_id = ? AND signal_strength IS NOT NULL "
            "ORDER BY id DESC LIMIT 1",
            (project_id,),
        ).fetchone()
        location_count = connection.execute(
            "SELECT COUNT(*) FROM map_points WHERE project_id = ?",
            (project_id,),
        ).fetchone()[0]
        weak_count = connection.execute(
            "SELECT COUNT(*) FROM wifi_readings "
            "WHERE project_id = ? AND signal_strength IS NOT NULL "
            "AND signal_strength < 40",
            (project_id,),
        ).fetchone()[0]
        diagnostic_count = connection.execute(
            "SELECT COUNT(*) FROM diagnostic_tests WHERE project_id = ?",
            (project_id,),
        ).fetchone()[0]
        latest_activity = connection.execute(
            "SELECT location_name, signal_strength, created_at "
            "FROM wifi_readings WHERE project_id = ? "
            "ORDER BY id DESC LIMIT 5",
            (project_id,),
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
    finally:
        connection.close()


@app.route("/api/diagnostics/run", methods=["POST"])
def run_diagnostics():
    data = request.get_json(silent=True) or {}
    map_point_id = data.get("map_point_id")
    project_id = get_or_create_project()
    connection = get_db_connection()
    try:
        if map_point_id:
            try:
                map_point_id = int(map_point_id)
            except (TypeError, ValueError):
                return jsonify({"success": False, "message": "Invalid location."}), 400
            location = connection.execute(
                "SELECT id, location_name FROM map_points "
                "WHERE id = ? AND project_id = ?",
                (map_point_id, project_id),
            ).fetchone()
            if not location:
                return jsonify({"success": False, "message": "Location not found."}), 404

        results = [
            check_internet(),
            measure_latency(),
            measure_packet_loss(),
            test_dns(),
        ]
        for result in results:
            connection.execute(
                "INSERT INTO diagnostic_tests "
                "(project_id, map_point_id, test_type, test_status, test_value, test_details) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    project_id,
                    map_point_id or None,
                    result["test"],
                    result["status"],
                    result["value"],
                    result["details"],
                ),
            )
        connection.commit()
        return jsonify({"success": True, "results": results})
    except Exception as error:
        connection.rollback()
        return jsonify({"success": False, "message": str(error)}), 500
    finally:
        connection.close()


@app.route("/api/diagnostics/history")
def diagnostic_history():
    project_id = get_or_create_project()
    connection = get_db_connection()
    try:
        rows = connection.execute(
            "SELECT dt.id, dt.test_type, dt.test_status, dt.test_value, "
            "dt.test_details, dt.created_at, mp.location_name "
            "FROM diagnostic_tests dt "
            "LEFT JOIN map_points mp ON mp.id = dt.map_point_id "
            "WHERE dt.project_id = ? ORDER BY dt.id DESC LIMIT 100",
            (project_id,),
        ).fetchall()
        return jsonify({
            "success": True,
            "history": [dict(row) for row in rows],
        })
    finally:
        connection.close()


@app.route("/api/diagnostics/locations")
def diagnostic_locations():
    project_id = get_or_create_project()
    connection = get_db_connection()
    try:
        rows = connection.execute(
            "SELECT id, location_name FROM map_points "
            "WHERE project_id = ? ORDER BY location_name",
            (project_id,),
        ).fetchall()
        return jsonify({"success": True, "locations": [dict(row) for row in rows]})
    finally:
        connection.close()


@app.route("/api/history")
def performance_history():
    project_id = get_or_create_project()
    connection = get_db_connection()
    try:
        readings = connection.execute(
            "SELECT id, location_name, signal_strength, created_at "
            "FROM wifi_readings WHERE project_id = ? "
            "ORDER BY id DESC LIMIT 100",
            (project_id,),
        ).fetchall()
        diagnostics = connection.execute(
            "SELECT id, test_type, test_status, test_value, test_details, created_at "
            "FROM diagnostic_tests WHERE project_id = ? "
            "ORDER BY id DESC LIMIT 100",
            (project_id,),
        ).fetchall()
        return jsonify({
            "success": True,
            "readings": [dict(row) for row in readings],
            "diagnostics": [dict(row) for row in diagnostics],
        })
    finally:
        connection.close()


@app.route("/api/diagnosis")
def diagnosis_summary():
    project_id = get_or_create_project()
    connection = get_db_connection()
    try:
        weak = connection.execute(
            "SELECT COUNT(*) FROM wifi_readings "
            "WHERE project_id = ? AND signal_strength IS NOT NULL "
            "AND signal_strength < 40",
            (project_id,),
        ).fetchone()[0]
        readings = connection.execute(
            "SELECT AVG(signal_strength) FROM wifi_readings "
            "WHERE project_id = ? AND signal_strength IS NOT NULL",
            (project_id,),
        ).fetchone()[0]
        failed = connection.execute(
            "SELECT COUNT(*) FROM diagnostic_tests "
            "WHERE project_id = ? AND test_status = 'Failed'",
            (project_id,),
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
    finally:
        connection.close()


@app.route("/api/reports/summary")
def report_summary():
    project_id = get_or_create_project()
    connection = get_db_connection()
    try:
        readings = connection.execute(
            "SELECT COUNT(*), AVG(signal_strength), MIN(signal_strength), "
            "MAX(signal_strength) FROM wifi_readings "
            "WHERE project_id = ? AND signal_strength IS NOT NULL",
            (project_id,),
        ).fetchone()
        diagnostic_count = connection.execute(
            "SELECT COUNT(*) FROM diagnostic_tests WHERE project_id = ?",
            (project_id,),
        ).fetchone()[0]
        weak_count = connection.execute(
            "SELECT COUNT(*) FROM wifi_readings "
            "WHERE project_id = ? AND signal_strength < 40",
            (project_id,),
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
    finally:
        connection.close()


@app.route("/api/wifi/scan")
def wifi_scan_api():

    result = scan_wifi()

    return jsonify(result)


@app.route("/api/floorplan", methods=["GET"])
def get_floorplan():

    project_id = get_or_create_project()

    connection = get_db_connection()

    floor_plan = connection.execute("""
        SELECT *
        FROM floor_plans
        WHERE project_id = ?
        ORDER BY id DESC
        LIMIT 1
    """, (project_id,)).fetchone()

    if not floor_plan:

        connection.close()

        return jsonify({
            "success": True,
            "uploaded": False,
            "message": "No floor plan uploaded yet."
        })

    floor_plan_id = floor_plan["id"] if hasattr(
        floor_plan, "keys"
    ) else floor_plan[0]

    filename = floor_plan["filename"] if hasattr(
        floor_plan, "keys"
    ) else floor_plan[2]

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
        "floor_plan_id": floor_plan_id,
        "image_url": f"/uploads/floorplans/{filename}",
        "width": image_width,
        "height": image_height,
        "router_position": dict(router_position) if router_position else None,
        "points": result_points
    })


def get_router_recommendation_context(connection, project_id):
    floor_plan = connection.execute("""
        SELECT id, filename
        FROM floor_plans
        WHERE project_id = ?
        ORDER BY id DESC
        LIMIT 1
    """, (project_id,)).fetchone()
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
        context = get_router_recommendation_context(connection, project_id)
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
        context = get_router_recommendation_context(connection, project_id)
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
        context = get_router_recommendation_context(connection, project_id)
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
        rows = connection.execute("""
            SELECT id, floor_plan_id, recommendation_type,
                recommended_x_percent, recommended_y_percent,
                coverage_score, details, created_at
            FROM router_recommendations
            WHERE project_id = ?
            ORDER BY id DESC
            LIMIT 50
        """, (project_id,)).fetchall()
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

        floor_plan = connection.execute("""
            SELECT id
            FROM floor_plans
            WHERE project_id = ?
            ORDER BY id DESC
            LIMIT 1
        """, (project_id,)).fetchone()

        if not floor_plan:

            return jsonify({
                "success": False,
                "message": "Upload a floor plan first."
            }), 400

        floor_plan_id = floor_plan["id"]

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
                location_name,
                signal_strength,
                created_at,
                map_point_id
            )
            VALUES (?, ?, ?, CURRENT_TIMESTAMP, ?)
        """, (
            project_id,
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
        rows = connection.execute("""
            SELECT
                mp.x_percent,
                mp.y_percent,
                wr.signal_strength
            FROM map_points mp
            JOIN wifi_readings wr
                ON wr.map_point_id = mp.id
            WHERE mp.project_id = ?
            ORDER BY wr.id DESC
        """, (project_id,)).fetchall()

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