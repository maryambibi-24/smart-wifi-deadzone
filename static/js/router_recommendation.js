let recommendationPoints = [];
let currentRouterPosition = null;
let pendingRouterPosition = null;
let latestRecommendation = null;
let selectedRecommendation = null;
let isPickingRouter = false;

document.addEventListener("DOMContentLoaded", () => {
    loadRecommendationFloorplan();
    loadRecommendationHistory();
    document.getElementById("pickRouterBtn").addEventListener("click", beginRouterSelection);
    document.getElementById("saveRouterBtn").addEventListener("click", saveRouterPosition);
    document.getElementById("recommendBtn").addEventListener("click", getRecommendation);
    document.getElementById("saveRecommendationBtn").addEventListener("click", saveRecommendation);
    document.getElementById("recommendationMapWrapper").addEventListener("click", selectRouterPosition);
    document.querySelectorAll('input[name="recommendationMode"]').forEach(input => {
        input.addEventListener("change", () => {
            document.querySelectorAll(".recommendation-mode").forEach(label => label.classList.remove("selected"));
            input.closest(".recommendation-mode").classList.add("selected");
            latestRecommendation = null;
            selectedRecommendation = null;
            document.getElementById("recommendationResults").hidden = true;
            renderRecommendationMarkers();
        });
    });
    const selectedMode = document.querySelector('input[name="recommendationMode"]:checked');
    selectedMode.closest(".recommendation-mode").classList.add("selected");
});

async function loadRecommendationFloorplan() {
    const message = document.getElementById("routerMessage");
    try {
        const response = await fetch("/api/floorplan");
        const data = await response.json();
        if (!response.ok || !data.success) {
            throw new Error(data.message || "Unable to load the floor plan.");
        }

        const wrapper = document.getElementById("recommendationMapWrapper");
        const emptyMap = document.getElementById("recommendationEmptyMap");
        const status = document.getElementById("recommendationMapStatus");
        if (!data.uploaded) {
            emptyMap.hidden = false;
            wrapper.hidden = true;
            status.textContent = "No Floor Plan";
            document.getElementById("pickRouterBtn").disabled = true;
            document.getElementById("recommendBtn").disabled = true;
            return;
        }

        emptyMap.hidden = true;
        wrapper.hidden = false;
        status.textContent = "Floor Plan Loaded";
        recommendationPoints = data.points || [];
        currentRouterPosition = data.router_position
            ? {
                x_percent: Number(data.router_position.x_percent),
                y_percent: Number(data.router_position.y_percent)
            }
            : null;

        const image = document.getElementById("recommendationFloorplan");
        image.onload = renderRecommendationMarkers;
        image.onerror = () => {
            status.textContent = "Floor Plan Image Unavailable";
            wrapper.hidden = true;
            emptyMap.hidden = false;
            document.querySelector("#recommendationEmptyMap h3").textContent =
                "Floor Plan Image Unavailable";
            document.querySelector("#recommendationEmptyMap p").textContent =
                "Re-upload this floor plan from Coverage Mapping before generating placement recommendations.";
            document.getElementById("pickRouterBtn").disabled = true;
            document.getElementById("recommendBtn").disabled = true;
            message.textContent = "The stored floor plan image is missing or unreadable.";
        };
        image.src = data.image_url;
        if (image.complete && image.naturalWidth) {
            renderRecommendationMarkers();
        }
        updateRouterPositionStatus();
        if (recommendationPoints.length < 2) {
            message.textContent = "At least two mapped locations with real Wi-Fi measurements are required. Add measurements in Coverage Mapping.";
        }
    } catch (error) {
        message.textContent = error.message;
        console.error("Recommendation floor plan load failed:", error);
    }
}

function beginRouterSelection() {
    if (document.getElementById("recommendationMapWrapper").hidden) {
        return;
    }
    isPickingRouter = true;
    pendingRouterPosition = null;
    document.getElementById("saveRouterBtn").hidden = true;
    document.getElementById("routerMessage").textContent =
        "Click the floor plan where the existing router is physically located.";
    renderRecommendationMarkers();
}

function selectRouterPosition(event) {
    if (!isPickingRouter) {
        return;
    }
    const rect = event.currentTarget.getBoundingClientRect();
    const x = ((event.clientX - rect.left) / rect.width) * 100;
    const y = ((event.clientY - rect.top) / rect.height) * 100;
    if (!Number.isFinite(x) || !Number.isFinite(y) || x < 0 || x > 100 || y < 0 || y > 100) {
        return;
    }

    pendingRouterPosition = {
        x_percent: Number(x.toFixed(2)),
        y_percent: Number(y.toFixed(2))
    };
    document.getElementById("saveRouterBtn").hidden = false;
    document.getElementById("routerMessage").textContent =
        "Selected router position: " + formatCoordinates(pendingRouterPosition) + ". Save to use it for recommendations.";
    renderRecommendationMarkers();
}

async function saveRouterPosition() {
    if (!pendingRouterPosition) {
        return;
    }
    const button = document.getElementById("saveRouterBtn");
    button.disabled = true;
    try {
        const response = await fetch("/api/router-position", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify(pendingRouterPosition)
        });
        const data = await response.json();
        if (!response.ok || !data.success) {
            throw new Error(data.message || "Unable to save router position.");
        }
        currentRouterPosition = data.router_position;
        pendingRouterPosition = null;
        isPickingRouter = false;
        button.hidden = true;
        document.getElementById("routerMessage").textContent = data.message;
        updateRouterPositionStatus();
        renderRecommendationMarkers();
    } catch (error) {
        document.getElementById("routerMessage").textContent = error.message;
    } finally {
        button.disabled = false;
    }
}

function updateRouterPositionStatus() {
    const status = document.getElementById("routerPositionStatus");
    status.textContent = currentRouterPosition
        ? "Current router marked at " + formatCoordinates(currentRouterPosition) + "."
        : "Current router position is not marked.";
}

function renderRecommendationMarkers() {
    const layer = document.getElementById("recommendationMarkers");
    if (!layer) {
        return;
    }
    layer.replaceChildren();

    recommendationPoints.forEach(point => {
        const marker = createMarker("measured-dot", point.location_name + " — measured " +
            (point.signal_strength == null ? "no reading" : point.signal_strength + "%"));
        marker.style.left = point.x_percent + "%";
        marker.style.top = point.y_percent + "%";
        layer.appendChild(marker);
    });

    if (currentRouterPosition) {
        const marker = createMarker("router-dot", "Existing router");
        marker.style.left = currentRouterPosition.x_percent + "%";
        marker.style.top = currentRouterPosition.y_percent + "%";
        layer.appendChild(marker);
    }
    if (pendingRouterPosition) {
        const marker = createMarker("router-dot pending-dot", "Selected router position");
        marker.style.left = pendingRouterPosition.x_percent + "%";
        marker.style.top = pendingRouterPosition.y_percent + "%";
        layer.appendChild(marker);
    }
    if (selectedRecommendation) {
        const type = selectedRecommendation.mode === "access_point"
            ? "access-point-dot"
            : "relocation-dot";
        const label = selectedRecommendation.mode === "access_point"
            ? "Recommended additional access point"
            : "Recommended relocated router";
        const marker = createMarker(type, label);
        marker.style.left = selectedRecommendation.position.x_percent + "%";
        marker.style.top = selectedRecommendation.position.y_percent + "%";
        layer.appendChild(marker);
    }
}

function createMarker(className, title) {
    const marker = document.createElement("span");
    marker.className = "recommendation-marker " + className;
    marker.title = title;
    marker.setAttribute("aria-label", title);
    return marker;
}

async function getRecommendation() {
    const mode = document.querySelector('input[name="recommendationMode"]:checked').value;
    const endpoint = mode === "relocation"
        ? "/api/router-recommendations/relocation"
        : "/api/router-recommendations/access-point";
    const button = document.getElementById("recommendBtn");
    const message = document.getElementById("routerMessage");
    button.disabled = true;
    button.textContent = "Calculating...";
    try {
        const response = await fetch(endpoint, {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({})
        });
        const data = await response.json();
        if (!response.ok || !data.success) {
            throw new Error(data.message || "Unable to calculate a recommendation.");
        }
        latestRecommendation = data;
        selectedRecommendation = {
            mode: data.mode,
            position: data.recommended
        };
        renderRecommendationMarkers();
        renderRecommendationResults(data, data.recommended);
        message.textContent = "Placement estimates are ready. Verify the recommendation with new on-site Wi-Fi measurements.";
    } catch (error) {
        message.textContent = error.message;
        console.error("Recommendation request failed:", error);
    } finally {
        button.disabled = false;
        button.innerHTML = '<i class="fa-solid fa-magnifying-glass-location"></i> Get Recommendation';
    }
}

function renderRecommendationResults(data, recommendation) {
    const results = document.getElementById("recommendationResults");
    results.hidden = false;
    document.getElementById("recommendationReason").textContent = recommendation.reason;
    document.getElementById("recommendedCoordinates").textContent =
        formatCoordinates(recommendation);
    document.getElementById("recommendedScore").textContent =
        recommendation.coverage_score.toFixed(1) + "%";
    document.getElementById("currentScore").textContent =
        data.current_coverage.coverage_score.toFixed(1) + "% (measured)";
    const delta = recommendation.improvement_over_current;
    document.getElementById("coverageChange").textContent =
        (delta > 0 ? "+" : "") + delta.toFixed(1) + " points";

    const improvedAreas = recommendation.improved_areas || [];
    document.getElementById("benefitAreas").textContent = improvedAreas.length
        ? "Weak areas expected to improve: " + improvedAreas.join(", ") + "."
        : "No measured weak areas reached the model's 5-point improvement threshold at this position.";
    renderRoomComparison(recommendation.predicted_points);
    renderRankedRecommendations(data);
    document.getElementById("modelDisclaimer").textContent =
        data.model.description + " " + data.model.assumptions.join(" ") +
        " This is an estimate, not a physically verified result.";
    document.getElementById("saveRecommendationMessage").textContent = "";
    results.scrollIntoView({behavior: "smooth", block: "start"});
}

function renderRoomComparison(points) {
    const table = document.getElementById("roomComparison");
    table.replaceChildren();
    points.forEach(point => {
        const row = document.createElement("tr");
        appendCell(row, point.location_name);
        appendCell(row, point.measured_signal_strength + "% (measured)");
        appendCell(row, point.estimated_signal_strength + "% (estimated)");
        appendCell(row, categoryLabel(point.category));
        table.appendChild(row);
    });
}

function renderRankedRecommendations(data) {
    const container = document.getElementById("rankedRecommendations");
    container.replaceChildren();
    data.recommendations.slice(1).forEach((recommendation, index) => {
        const row = document.createElement("button");
        row.type = "button";
        row.className = "ranked-recommendation";
        const position = document.createElement("span");
        position.textContent = "#" + (index + 2) + " — " + formatCoordinates(recommendation);
        const score = document.createElement("strong");
        score.textContent = recommendation.coverage_score.toFixed(1) + "% weighted coverage";
        row.append(position, score);
        row.addEventListener("click", () => {
            selectedRecommendation = {
                mode: latestRecommendation.mode,
                position: recommendation
            };
            renderRecommendationMarkers();
            renderRecommendationResults(latestRecommendation, recommendation);
        });
        container.appendChild(row);
    });
    if (!container.childElementCount) {
        const empty = document.createElement("p");
        empty.className = "small-label";
        empty.textContent = "No other ranked positions.";
        container.appendChild(empty);
    }
}

async function saveRecommendation() {
    if (!latestRecommendation || !selectedRecommendation) {
        return;
    }
    const recommendation = selectedRecommendation.position;
    const details = {
        reason: recommendation.reason,
        improved_areas: recommendation.improved_areas,
        predicted_points: recommendation.predicted_points,
        model: latestRecommendation.model
    };
    const message = document.getElementById("saveRecommendationMessage");
    try {
        const response = await fetch("/api/router-recommendations/save", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
                recommendation_type: latestRecommendation.mode,
                x_percent: recommendation.x_percent,
                y_percent: recommendation.y_percent,
                coverage_score: recommendation.coverage_score,
                details
            })
        });
        const data = await response.json();
        if (!response.ok || !data.success) {
            throw new Error(data.message || "Unable to save recommendation.");
        }
        message.textContent = data.message;
        await loadRecommendationHistory();
    } catch (error) {
        message.textContent = error.message;
    }
}

async function loadRecommendationHistory() {
    const table = document.getElementById("recommendationHistory");
    try {
        const response = await fetch("/api/router-recommendations/history");
        const data = await response.json();
        if (!response.ok || !data.success) {
            throw new Error(data.message || "Unable to load recommendation history.");
        }
        table.replaceChildren();
        if (!data.history.length) {
            const row = document.createElement("tr");
            appendCell(row, "No recommendations saved yet.", 4);
            table.appendChild(row);
            return;
        }
        data.history.forEach(item => {
            const row = document.createElement("tr");
            appendCell(row, item.recommendation_type === "access_point"
                ? "Additional access point"
                : "Router relocation");
            appendCell(row, formatCoordinates({
                x_percent: item.recommended_x_percent,
                y_percent: item.recommended_y_percent
            }));
            appendCell(row, Number(item.coverage_score).toFixed(1) + "%");
            appendCell(row, item.created_at);
            table.appendChild(row);
        });
    } catch (error) {
        table.replaceChildren();
        const row = document.createElement("tr");
        appendCell(row, error.message, 4);
        table.appendChild(row);
    }
}

function appendCell(row, text, span) {
    const cell = document.createElement("td");
    cell.textContent = text == null ? "--" : String(text);
    if (span) {
        cell.colSpan = span;
    }
    row.appendChild(cell);
}

function formatCoordinates(position) {
    return "X " + Number(position.x_percent).toFixed(1) + "%, Y " +
        Number(position.y_percent).toFixed(1) + "%";
}

function categoryLabel(category) {
    const names = {
        excellent: "Excellent",
        good: "Good",
        fair: "Fair",
        weak: "Weak",
        very_weak: "Very Weak"
    };
    return names[category] || "Unknown";
}
