"""Distance-based router and access-point placement estimates."""

import math


SIGNAL_THRESHOLDS = {
    "excellent": 80,
    "good": 60,
    "fair": 40,
    "weak": 20,
    "very_weak": 0,
}

CATEGORY_WEIGHTS = {
    "excellent": 1.0,
    "good": 1.25,
    "fair": 1.75,
    "weak": 2.5,
    "very_weak": 3.0,
}

GRID_STEP_PERCENT = 10
MIN_READINGS = 2
DEFAULT_ATTENUATION_PER_DECADE = 18.0
MIN_ATTENUATION_PER_DECADE = 4.0
MAX_ATTENUATION_PER_DECADE = 35.0
ACCESS_POINT_OUTPUT_REDUCTION_PERCENT = 15.0


class RecommendationError(ValueError):
    """Raised when a recommendation cannot be calculated from the survey."""


def _category(signal):
    for category, threshold in SIGNAL_THRESHOLDS.items():
        if signal >= threshold:
            return category
    return "very_weak"


def _distance_pixels(first, second, width, height):
    dx = (first["x_percent"] - second["x_percent"]) * width / 100
    dy = (first["y_percent"] - second["y_percent"]) * height / 100
    return math.hypot(dx, dy)


def _calibrate_path_loss(points, router_position, width, height):
    reference_distance = max(min(width, height) * 0.01, 1.0)
    samples = []

    for point in points:
        distance = _distance_pixels(point, router_position, width, height)
        ratio = max(distance / reference_distance, 1.0)
        samples.append((math.log10(ratio), point["signal_strength"]))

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
    else:
        attenuation = DEFAULT_ATTENUATION_PER_DECADE

    intercept = sum(
        signal + attenuation * x for x, signal in samples
    ) / len(samples)
    return intercept, attenuation, reference_distance


def _signal_at(candidate, point, model, width, height, output_reduction=0):
    intercept, attenuation, reference_distance = model
    distance = _distance_pixels(candidate, point, width, height)
    ratio = max(distance / reference_distance, 1.0)
    estimate = (
        intercept
        - output_reduction
        - attenuation * math.log10(ratio)
    )
    return round(max(0.0, min(100.0, estimate)), 1)


def _weight(signal):
    return CATEGORY_WEIGHTS[_category(signal)]


def _coverage_score(points, estimated_signals):
    total_weight = sum(_weight(point["signal_strength"]) for point in points)
    weighted_signal = sum(
        _weight(point["signal_strength"]) * estimated_signals[point["id"]]
        for point in points
    )
    return round(weighted_signal / total_weight, 1)


def _candidate_positions(points, router_position):
    candidates = {
        (float(x), float(y))
        for x in range(0, 101, GRID_STEP_PERCENT)
        for y in range(0, 101, GRID_STEP_PERCENT)
    }
    candidates.update(
        (float(point["x_percent"]), float(point["y_percent"]))
        for point in points
    )
    candidates.discard(
        (float(router_position["x_percent"]), float(router_position["y_percent"]))
    )
    return [
        {"x_percent": x, "y_percent": y}
        for x, y in candidates
    ]


def _point_estimates(
    points, candidate, router_position, model, width, height, mode
):
    estimates = {}
    details = []

    for point in points:
        new_signal = _signal_at(candidate, point, model, width, height)
        if mode == "access_point":
            access_point_signal = _signal_at(
                candidate,
                point,
                model,
                width,
                height,
                ACCESS_POINT_OUTPUT_REDUCTION_PERCENT,
            )
            new_signal = max(
                point["signal_strength"],
                _signal_at(
                    router_position,
                    point,
                    model,
                    width,
                    height,
                ),
                access_point_signal,
            )

        estimates[point["id"]] = round(new_signal, 1)
        details.append({
            "map_point_id": point["id"],
            "location_name": point["location_name"],
            "measured_signal_strength": point["signal_strength"],
            "estimated_signal_strength": round(new_signal, 1),
            "category": _category(new_signal),
        })

    return estimates, details


def recommend_positions(points, router_position, width, height, mode, limit=5):
    """Rank candidate positions using weighted estimated signal coverage."""
    if mode not in {"relocation", "access_point"}:
        raise RecommendationError("Unknown recommendation mode.")
    if not isinstance(width, (int, float)) or not isinstance(height, (int, float)):
        raise RecommendationError("Floor plan dimensions are unavailable.")
    if width <= 0 or height <= 0:
        raise RecommendationError("Floor plan dimensions are invalid.")
    if len(points) < MIN_READINGS:
        raise RecommendationError(
            f"At least {MIN_READINGS} mapped Wi-Fi measurements are required."
        )
    if router_position is None:
        raise RecommendationError(
            "Mark the existing router position on the floor plan first."
        )
    for coordinate in ("x_percent", "y_percent"):
        value = router_position.get(coordinate)
        if not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 100:
            raise RecommendationError("The existing router position is invalid.")

    for point in points:
        if (
            not 0 <= point["x_percent"] <= 100
            or not 0 <= point["y_percent"] <= 100
            or not 0 <= point["signal_strength"] <= 100
        ):
            raise RecommendationError("A mapped measurement contains invalid data.")

    model = _calibrate_path_loss(points, router_position, width, height)
    current_estimates = {
        point["id"]: float(point["signal_strength"])
        for point in points
    }
    current_score = _coverage_score(points, current_estimates)
    candidates = _candidate_positions(points, router_position)
    ranked = []

    for candidate in candidates:
        estimates, predicted_points = _point_estimates(
            points, candidate, router_position, model, width, height, mode
        )
        score = _coverage_score(points, estimates)
        improved_areas = [
            item["location_name"]
            for item in predicted_points
            if (
                item["measured_signal_strength"] < SIGNAL_THRESHOLDS["fair"]
                and item["estimated_signal_strength"]
                >= item["measured_signal_strength"] + 5
            )
        ]
        ranked.append({
            "x_percent": round(candidate["x_percent"], 2),
            "y_percent": round(candidate["y_percent"], 2),
            "coverage_score": score,
            "improvement_over_current": round(score - current_score, 1),
            "predicted_points": predicted_points,
            "improved_areas": improved_areas,
        })

    ranked.sort(
        key=lambda item: (
            -item["coverage_score"],
            -item["improvement_over_current"],
            item["y_percent"],
            item["x_percent"],
        )
    )
    ranked = ranked[:max(1, min(int(limit), 10))]

    for rank, candidate in enumerate(ranked, start=1):
        if mode == "relocation":
            candidate["reason"] = (
                f"Ranked #{rank} of the tested positions with a weighted "
                f"estimated signal score of {candidate['coverage_score']}%; "
                "weaker measured rooms carry more weight."
            )
        elif candidate["improved_areas"]:
            room_list = ", ".join(candidate["improved_areas"])
            candidate["reason"] = (
                f"Ranked #{rank} by combined coverage estimate and is "
                f"expected to improve weak areas: {room_list}."
            )
        else:
            candidate["reason"] = (
                f"Ranked #{rank} by combined coverage estimate; no weak "
                "measured area meets the five-point improvement threshold."
            )

    return {
        "mode": mode,
        "recommended": ranked[0] if ranked else None,
        "recommendations": ranked,
        "current_coverage": {
            "coverage_score": current_score,
            "points": [
                {
                    "map_point_id": point["id"],
                    "location_name": point["location_name"],
                    "measured_signal_strength": point["signal_strength"],
                    "category": _category(point["signal_strength"]),
                }
                for point in points
            ],
        },
        "model": {
            "description": (
                "Distance-based log-distance estimate calibrated to the latest "
                "measured signal percentages and the marked current router location."
            ),
            "attenuation_per_distance_decade": round(model[1], 1),
            "access_point_output_reduction_percent": (
                ACCESS_POINT_OUTPUT_REDUCTION_PERCENT
            ),
            "thresholds": dict(SIGNAL_THRESHOLDS),
            "assumptions": [
                "Floor-plan distances are estimated from image dimensions and normalized map coordinates.",
                "Walls, floors, materials, interference, antenna orientation, and client roaming are not modeled.",
                "The additional access point is modeled 15 signal-percentage points below the existing router; combined coverage uses the stronger estimated signal.",
                "Predictions are estimates from a distance-decay model, not measured or physically verified Wi-Fi performance.",
            ],
            "coverage_score_definition": (
                "Weighted mean estimated signal percentage; weak and very-weak measured rooms "
                "receive higher weights (2.5 and 3.0) than fair, good, and excellent rooms "
                "(1.75, 1.25, and 1.0)."
            ),
        },
    }
