"""Distance-and-obstacle Wi-Fi coverage simulation."""

import math


DEFAULT_ATTENUATION_PER_DECADE = 18.0
MIN_ATTENUATION_PER_DECADE = 4.0
MAX_ATTENUATION_PER_DECADE = 35.0
HEATMAP_SIZE = 21
SEARCH_STEP_PERCENT = 10
MAX_WALLS = 40


class SimulationError(ValueError):
    """Raised when simulator input cannot produce a reliable result."""


def _number(value, label, minimum, maximum):
    if isinstance(value, bool):
        raise SimulationError(f"{label} must be a number from {minimum} to {maximum}.")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise SimulationError(
            f"{label} must be a number from {minimum} to {maximum}."
        ) from None
    if not math.isfinite(number) or not minimum <= number <= maximum:
        raise SimulationError(f"{label} must be a number from {minimum} to {maximum}.")
    return number


def _position(value, label):
    if not isinstance(value, dict):
        raise SimulationError(f"{label} position is required.")
    return {
        "x_percent": _number(value.get("x_percent"), f"{label} X", 0, 100),
        "y_percent": _number(value.get("y_percent"), f"{label} Y", 0, 100),
    }


def _validate_walls(walls):
    if walls is None:
        walls = []
    if not isinstance(walls, list) or len(walls) > MAX_WALLS:
        raise SimulationError(f"Provide no more than {MAX_WALLS} wall segments.")

    validated = []
    for wall in walls:
        if not isinstance(wall, dict):
            raise SimulationError("Each wall must contain two endpoints.")
        validated.append({
            key: _number(wall.get(key), f"Wall {key}", 0, 100)
            for key in ("x1_percent", "y1_percent", "x2_percent", "y2_percent")
        })
    return validated


def _orientation(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _segments_cross(first, second, wall):
    a = (
        first["x_percent"],
        first["y_percent"],
    )
    b = (
        second["x_percent"],
        second["y_percent"],
    )
    c = (wall["x1_percent"], wall["y1_percent"])
    d = (wall["x2_percent"], wall["y2_percent"])
    denominator = (b[0] - a[0]) * (d[1] - c[1]) - (
        b[1] - a[1]
    ) * (d[0] - c[0])
    if abs(denominator) < 1e-9:
        return False

    t = ((c[0] - a[0]) * (d[1] - c[1]) - (
        c[1] - a[1]
    ) * (d[0] - c[0])) / denominator
    u = ((c[0] - a[0]) * (b[1] - a[1]) - (
        c[1] - a[1]
    ) * (b[0] - a[0])) / denominator
    return 1e-9 < t < 1 - 1e-9 and 0 <= u <= 1


def _fit_distance_model(points, current_position, width, height):
    reference_distance = max(min(width, height) * 0.01, 1.0)
    samples = []
    for point in points:
        dx = (point["x_percent"] - current_position["x_percent"]) * width / 100
        dy = (point["y_percent"] - current_position["y_percent"]) * height / 100
        distance = math.hypot(dx, dy)
        ratio = max(distance / reference_distance, 1.0)
        samples.append((math.log10(ratio), point["signal_strength"]))

    attenuation = DEFAULT_ATTENUATION_PER_DECADE
    if len(samples) >= 2:
        mean_x = sum(sample[0] for sample in samples) / len(samples)
        mean_signal = sum(sample[1] for sample in samples) / len(samples)
        variance = sum((x - mean_x) ** 2 for x, _ in samples)
        if variance > 1e-9:
            slope = -sum(
                (x - mean_x) * (signal - mean_signal)
                for x, signal in samples
            ) / variance
            attenuation = max(
                MIN_ATTENUATION_PER_DECADE,
                min(MAX_ATTENUATION_PER_DECADE, slope),
            )

    if samples:
        baseline = sum(
            signal + attenuation * distance_log
            for distance_log, signal in samples
        ) / len(samples)
        source = "calibrated from saved Wi-Fi readings"
    else:
        baseline = 100.0
        source = "default distance-only estimate"

    return baseline, attenuation, reference_distance, source


def _signal_at(
    source_position,
    sample_position,
    model,
    walls,
    wall_attenuation,
    width,
    height,
):
    baseline, attenuation, reference_distance, _ = model
    dx = (source_position["x_percent"] - sample_position["x_percent"]) * width / 100
    dy = (source_position["y_percent"] - sample_position["y_percent"]) * height / 100
    distance = math.hypot(dx, dy)
    distance_ratio = max(distance / reference_distance, 1.0)
    crossings = sum(
        _segments_cross(source_position, sample_position, wall)
        for wall in walls
    )
    signal = (
        baseline
        - attenuation * math.log10(distance_ratio)
        - crossings * wall_attenuation
    )
    return round(max(0.0, min(100.0, signal)), 1)


def _heatmap(position, model, walls, wall_attenuation, width, height, size):
    cells = []
    for row in range(size):
        y_percent = (row + 0.5) * 100 / size
        for column in range(size):
            x_percent = (column + 0.5) * 100 / size
            cells.append({
                "x_percent": x_percent,
                "y_percent": y_percent,
                "signal_strength": _signal_at(
                    position,
                    {"x_percent": x_percent, "y_percent": y_percent},
                    model,
                    walls,
                    wall_attenuation,
                    width,
                    height,
                ),
            })
    return cells


def _coverage_score(values, objective):
    if objective == "average":
        return round(sum(values) / len(values), 1)

    weights = [
        3.0 if value < 40 else 2.0 if value < 60 else 1.0
        for value in values
    ]
    return round(
        sum(value * weight for value, weight in zip(values, weights))
        / sum(weights),
        1,
    )


def _score_position(
    position, model, walls, wall_attenuation, width, height, objective
):
    values = [
        cell["signal_strength"]
        for cell in _heatmap(
            position,
            model,
            walls,
            wall_attenuation,
            width,
            height,
            11,
        )
    ]
    return _coverage_score(values, objective)


def simulate_coverage(
    points,
    current_position,
    candidate_position,
    width,
    height,
    objective="average",
    walls=None,
    wall_attenuation=10,
    find_best=False,
):
    """Return current/candidate heatmaps and optionally the best grid position."""
    if not isinstance(width, (int, float)) or not math.isfinite(width) or width <= 0:
        raise SimulationError("Floor-plan image width is unavailable or invalid.")
    if not isinstance(height, (int, float)) or not math.isfinite(height) or height <= 0:
        raise SimulationError("Floor-plan image height is unavailable or invalid.")
    width, height = float(width), float(height)
    if not isinstance(objective, str) or objective not in {
        "average", "weak_areas"
    }:
        raise SimulationError("Choose average coverage or prioritize weak areas.")
    if not isinstance(find_best, bool):
        raise SimulationError("find_best must be true or false.")

    validated_points = []
    if not isinstance(points, list):
        raise SimulationError("Measurement data must be a list.")
    for point in points:
        if not isinstance(point, dict):
            raise SimulationError("Each measurement must contain a position and signal.")
        validated_points.append({
            "x_percent": _number(point.get("x_percent"), "Measurement X", 0, 100),
            "y_percent": _number(point.get("y_percent"), "Measurement Y", 0, 100),
            "signal_strength": _number(
                point.get("signal_strength"), "Measured signal", 0, 100
            ),
        })

    if current_position is not None:
        current_position = _position(current_position, "Current router")
    if candidate_position is not None:
        candidate_position = _position(candidate_position, "Candidate router")
    if candidate_position is None and not find_best:
        raise SimulationError("Choose a candidate router position.")

    validated_walls = _validate_walls(walls)
    wall_attenuation = _number(
        wall_attenuation, "Wall attenuation", 0, 50
    )

    if validated_points and current_position:
        model = _fit_distance_model(
            validated_points, current_position, width, height
        )
    else:
        model = (
            100.0,
            DEFAULT_ATTENUATION_PER_DECADE,
            max(min(width, height) * 0.01, 1.0),
            "default distance-only estimate",
        )

    best_position = None
    best_score = None
    if find_best:
        for y in range(0, 101, SEARCH_STEP_PERCENT):
            for x in range(0, 101, SEARCH_STEP_PERCENT):
                position = {
                    "x_percent": float(x),
                    "y_percent": float(y),
                }
                score = _score_position(
                    position,
                    model,
                    validated_walls,
                    wall_attenuation,
                    width,
                    height,
                    objective,
                )
                if best_score is None or score > best_score:
                    best_position = position
                    best_score = score
        candidate_position = best_position

    current_result = None
    if current_position:
        current_heatmap = _heatmap(
            current_position,
            model,
            validated_walls,
            wall_attenuation,
            width,
            height,
            HEATMAP_SIZE,
        )
        current_result = {
            "position": current_position,
            "coverage_score": _coverage_score(
                [cell["signal_strength"] for cell in current_heatmap],
                objective,
            ),
            "heatmap": current_heatmap,
        }

    candidate_heatmap = _heatmap(
        candidate_position,
        model,
        validated_walls,
        wall_attenuation,
        width,
        height,
        HEATMAP_SIZE,
    )
    candidate_result = {
        "position": candidate_position,
        "coverage_score": _coverage_score(
            [cell["signal_strength"] for cell in candidate_heatmap],
            objective,
        ),
        "heatmap": candidate_heatmap,
    }
    if current_result:
        candidate_result["improvement_over_current"] = round(
            candidate_result["coverage_score"] - current_result["coverage_score"],
            1,
        )

    return {
        "objective": objective,
        "current": current_result,
        "candidate": candidate_result,
        "best_position": best_position,
        "best_score": best_score,
        "model": {
            "description": (
                "Distance-based log-distance estimate with optional wall "
                "crossing penalties."
            ),
            "data_source": model[3],
            "attenuation_per_distance_decade": round(model[1], 1),
            "wall_count": len(validated_walls),
            "wall_attenuation_per_crossing": wall_attenuation,
            "heatmap_grid_size": HEATMAP_SIZE,
            "score_objective": objective,
            "measurements_are_actual": True,
            "simulation_is_estimated": True,
            "limitations": [
                "Walls are user-drawn line segments and each crossing applies the same configured signal-percentage penalty.",
                "Materials, antenna orientation, interference, client roaming, and furniture are not modeled.",
                "Estimates are for comparison only and must be validated with new on-site Wi-Fi measurements.",
            ],
        },
    }
