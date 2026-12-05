
def generate_idw_heatmap(points, grid_size=50, power=2):
    """
    Generate estimated Wi-Fi signal values using
    Inverse Distance Weighting (IDW).

    points: List of dictionaries containing:
        x_percent, y_percent, signal_strength

    grid_size: Number of grid cells per direction.
    power: Controls how strongly nearby measurements influence estimates.
    """

    valid_points = []

    for point in points:
        try:
            x = float(point["x_percent"])
            y = float(point["y_percent"])
            signal = float(point["signal_strength"])

            if (
                0 <= x <= 100
                and 0 <= y <= 100
                and 0 <= signal <= 100
            ):
                valid_points.append((x, y, signal))

        except (KeyError, TypeError, ValueError):
            continue

    if not valid_points:
        raise ValueError("No valid Wi-Fi measurements available.")

    if grid_size < 2 or power <= 0:
        raise ValueError("Invalid grid size or IDW power.")

    heatmap = []

    for row in range(grid_size):
        y = row * 100 / (grid_size - 1)

        for col in range(grid_size):
            x = col * 100 / (grid_size - 1)

            weighted_sum = 0
            total_weight = 0
            exact_value = None

            for px, py, signal in valid_points:
                distance = ((x - px) ** 2 + (y - py) ** 2) ** 0.5

                # If the grid position matches a measured point,
                # use its actual measurement.
                if distance < 0.000001:
                    exact_value = signal
                    break

                weight = 1 / (distance ** power)

                weighted_sum += signal * weight
                total_weight += weight

            if exact_value is not None:
                estimated_signal = exact_value
            else:
                estimated_signal = weighted_sum / total_weight

            heatmap.append({
                "x": round(x, 2),
                "y": round(y, 2),
                "signal_strength": round(
                    max(0, min(100, estimated_signal)), 2
                )
            })

    return heatmap


def get_signal_category(signal):
    """Classify a signal percentage into a coverage category."""

    if signal >= 80:
        return "excellent"

    elif signal >= 60:
        return "good"

    elif signal >= 40:
        return "moderate"

    elif signal >= 20:
        return "weak"

    else:
        return "very_weak"
