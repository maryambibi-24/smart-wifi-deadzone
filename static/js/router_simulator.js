let simulatorFloors = [];
let simulatorFloorId = null;
let simulatorFloorData = null;
let currentRouterPosition = null;
let pendingCurrentRouterPosition = null;
let candidateRouterPosition = null;
let measuredPoints = [];
let wallSegments = [];
let drawingWalls = false;
let markingCurrentRouter = false;
let draggingCandidate = false;
let wallStart = null;
let draftWall = null;
let activeSimulationController = null;
let floorLoadSequence = 0;
let latestSimulationResult = null;

document.addEventListener("DOMContentLoaded", () => {
    document.getElementById("simulatorFloorSelect").addEventListener(
        "change", event => loadSimulatorFloor(event.target.value)
    );
    document.getElementById("simulatorObjective").addEventListener(
        "change", () => runSimulation(false)
    );
    document.getElementById("wallAttenuation").addEventListener(
        "change", () => runSimulation(false)
    );
    document.getElementById("markCurrentRouterBtn").addEventListener(
        "click", beginMarkingCurrentRouter
    );
    document.getElementById("saveCurrentRouterBtn").addEventListener(
        "click", saveCurrentRouterPosition
    );
    document.getElementById("drawWallBtn").addEventListener(
        "click", toggleWallDrawing
    );
    document.getElementById("clearWallsBtn").addEventListener(
        "click", clearWalls
    );
    document.getElementById("findBestPositionBtn").addEventListener(
        "click", () => runSimulation(true)
    );
    document.getElementById("simulatePositionBtn").addEventListener(
        "click", () => runSimulation(false)
    );
    const candidateMap = document.getElementById("candidateSimulationMap");
    candidateMap.addEventListener("pointerdown", handleMapPointerDown);
    candidateMap.addEventListener("pointermove", handleMapPointerMove);
    candidateMap.addEventListener("pointerup", handleMapPointerUp);
    candidateMap.addEventListener("pointercancel", handleMapPointerUp);
    window.addEventListener("resize", redrawHeatmaps);
    loadSimulatorFloors();
});

async function loadSimulatorFloors() {
    const selector = document.getElementById("simulatorFloorSelect");
    try {
        const response = await fetch("/api/floors");
        const data = await response.json();
        if (!response.ok || !data.success) {
            throw new Error(data.message || "Unable to load building floors.");
        }

        simulatorFloors = data.floors || [];
        selector.replaceChildren();
        simulatorFloors.forEach(floor => {
            selector.add(new Option(floor.floor_name, floor.id));
        });
        if (!simulatorFloors.length) {
            setEmptyState(
                "No Floors Yet",
                "Create a floor and upload its plan from Coverage Mapping first."
            );
            setMessage("No building floors are available.");
            return;
        }

        const latestFloor = simulatorFloors[simulatorFloors.length - 1];
        selector.value = String(latestFloor.id);
        await loadSimulatorFloor(selector.value);
    } catch (error) {
        setMessage(error.message);
        setEmptyState("Unable to Load Floors", error.message);
    }
}

async function loadSimulatorFloor(floorId) {
    const loadSequence = ++floorLoadSequence;
    if (activeSimulationController) {
        activeSimulationController.abort();
        activeSimulationController = null;
    }
    simulatorFloorId = floorId;
    simulatorFloorData = null;
    latestSimulationResult = null;
    currentRouterPosition = null;
    pendingCurrentRouterPosition = null;
    candidateRouterPosition = null;
    measuredPoints = [];
    wallSegments = [];
    drawingWalls = false;
    markingCurrentRouter = false;
    draggingCandidate = false;
    wallStart = null;
    draftWall = null;
    latestBestPosition = false;
    document.getElementById("saveCurrentRouterBtn").hidden = true;
    updateActionButtons(false);
    setMessage("Loading the selected floor plan...");

    try {
        const response = await fetch(
            "/api/floorplan?floor_id=" + encodeURIComponent(floorId)
        );
        const data = await response.json();
        if (loadSequence !== floorLoadSequence) {
            return;
        }
        if (!response.ok || !data.success) {
            throw new Error(data.message || "Unable to load the selected floor.");
        }
        if (!data.uploaded) {
            document.getElementById("simulatorWorkspace").hidden = true;
            setEmptyState(
                "No Floor Plan Uploaded",
                "Upload a floor plan for this floor from Coverage Mapping before simulating."
            );
            setMessage(data.message || "The selected floor has no uploaded plan.");
            return;
        }

        simulatorFloorData = data;
        currentRouterPosition = data.router_position
            ? {
                x_percent: Number(data.router_position.x_percent),
                y_percent: Number(data.router_position.y_percent)
            }
            : null;
        candidateRouterPosition = currentRouterPosition
            ? {...currentRouterPosition}
            : {x_percent: 50, y_percent: 50};
        measuredPoints = (data.points || []).filter(
            point => point.signal_strength != null
        );
        document.getElementById("simulatorFloorName").textContent =
            data.floor_name || "Selected floor";
        document.getElementById("simulatorWorkspace").hidden = false;
        document.getElementById("simulatorEmpty").hidden = true;
        await loadMapImages(data.image_url);
        if (loadSequence !== floorLoadSequence) {
            return;
        }
        renderMapMarkers();
        renderWallSegments();
        updateActionButtons(true);
        if (measuredPoints.length) {
            setMessage(
                measuredPoints.length + " actual Wi-Fi measurement" +
                (measuredPoints.length === 1 ? "" : "s") +
                " available to calibrate the estimate."
            );
        } else {
            setMessage(
                "No saved measurements on this floor. Simulation will use the default distance-decay estimate."
            );
        }
        await runSimulation(false);
    } catch (error) {
        if (loadSequence !== floorLoadSequence) {
            return;
        }
        document.getElementById("simulatorWorkspace").hidden = true;
        setEmptyState("Unable to Load Floor Plan", error.message);
        setMessage(error.message);
        console.error("Simulator floor plan load failed:", error);
    }
}

async function loadMapImages(imageUrl) {
    const images = [
        document.getElementById("currentSimulationImage"),
        document.getElementById("candidateSimulationImage")
    ];
    await Promise.all(images.map(image => new Promise((resolve, reject) => {
        image.onload = resolve;
        image.onerror = () => reject(new Error("The floor plan image could not be loaded."));
        image.src = imageUrl;
        if (image.complete && image.naturalWidth) {
            resolve();
        }
    })));
}

function setEmptyState(title, message) {
    document.getElementById("simulatorEmptyTitle").textContent = title;
    document.getElementById("simulatorEmptyMessage").textContent = message;
    document.getElementById("simulatorEmpty").hidden = false;
    document.getElementById("simulatorWorkspace").hidden = true;
}

function setMessage(message) {
    document.getElementById("simulatorMessage").textContent = message;
}

function updateActionButtons(enabled) {
    [
        "markCurrentRouterBtn",
        "drawWallBtn",
        "clearWallsBtn",
        "findBestPositionBtn",
        "simulatePositionBtn"
    ].forEach(id => {
        document.getElementById(id).disabled = !enabled;
    });
    document.getElementById("clearWallsBtn").disabled =
        !enabled || wallSegments.length === 0;
}

function beginMarkingCurrentRouter() {
    markingCurrentRouter = !markingCurrentRouter;
    drawingWalls = false;
    document.getElementById("drawWallBtn").classList.remove("selected");
    document.getElementById("drawWallBtn").innerHTML =
        '<i class="fa-solid fa-grip-lines"></i> Draw Wall';
    document.getElementById("markCurrentRouterBtn").classList.toggle(
        "selected", markingCurrentRouter
    );
    setMessage(markingCurrentRouter
        ? "Click the floor plan to mark the actual current router position."
        : "Current router marking cancelled."
    );
}

async function saveCurrentRouterPosition() {
    if (!pendingCurrentRouterPosition || !simulatorFloorId) {
        return;
    }
    const button = document.getElementById("saveCurrentRouterBtn");
    button.disabled = true;
    try {
        const response = await fetch("/api/router-position", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
                floor_id: simulatorFloorId,
                ...pendingCurrentRouterPosition
            })
        });
        const data = await response.json();
        if (!response.ok || !data.success) {
            throw new Error(data.message || "Unable to save the current router position.");
        }
        currentRouterPosition = data.router_position;
        pendingCurrentRouterPosition = null;
        button.hidden = true;
        renderMapMarkers();
        setMessage("Current router position saved for this floor.");
        await runSimulation(false);
    } catch (error) {
        setMessage(error.message);
    } finally {
        button.disabled = false;
    }
}

function toggleWallDrawing() {
    drawingWalls = !drawingWalls;
    markingCurrentRouter = false;
    document.getElementById("markCurrentRouterBtn").classList.remove("selected");
    document.getElementById("drawWallBtn").classList.toggle("selected", drawingWalls);
    document.getElementById("drawWallBtn").innerHTML = drawingWalls
        ? '<i class="fa-solid fa-grip-lines"></i> Finish Drawing Walls'
        : '<i class="fa-solid fa-grip-lines"></i> Draw Wall';
    setMessage(drawingWalls
        ? "Drag across the plan to add a wall or obstacle line. Each crossing applies the configured penalty."
        : "Wall drawing finished."
    );
}

function clearWalls() {
    wallSegments = [];
    draftWall = null;
    renderWallSegments();
    updateActionButtons(true);
    runSimulation(false);
}

function pointerPosition(event) {
    const bounds = event.currentTarget.getBoundingClientRect();
    return {
        x_percent: Math.max(0, Math.min(
            100, (event.clientX - bounds.left) / bounds.width * 100
        )),
        y_percent: Math.max(0, Math.min(
            100, (event.clientY - bounds.top) / bounds.height * 100
        ))
    };
}

function handleMapPointerDown(event) {
    if (!simulatorFloorData) {
        return;
    }
    const position = pointerPosition(event);
    if (markingCurrentRouter) {
        pendingCurrentRouterPosition = position;
        markingCurrentRouter = false;
        document.getElementById("markCurrentRouterBtn").classList.remove("selected");
        document.getElementById("saveCurrentRouterBtn").hidden = false;
        renderMapMarkers();
        setMessage("Review the current-router marker, then save it for this floor.");
        return;
    }
    if (drawingWalls) {
        wallStart = position;
        draftWall = {
            x1_percent: position.x_percent,
            y1_percent: position.y_percent,
            x2_percent: position.x_percent,
            y2_percent: position.y_percent
        };
        event.currentTarget.setPointerCapture(event.pointerId);
        renderWallSegments();
        return;
    }

    draggingCandidate = true;
    candidateRouterPosition = position;
    event.currentTarget.setPointerCapture(event.pointerId);
    renderMapMarkers();
}

function handleMapPointerMove(event) {
    if (wallStart) {
        const position = pointerPosition(event);
        draftWall.x2_percent = position.x_percent;
        draftWall.y2_percent = position.y_percent;
        renderWallSegments();
    } else if (draggingCandidate) {
        candidateRouterPosition = pointerPosition(event);
        renderMapMarkers();
    }
}

function handleMapPointerUp(event) {
    if (wallStart && draftWall) {
        const length = Math.hypot(
            draftWall.x2_percent - draftWall.x1_percent,
            draftWall.y2_percent - draftWall.y1_percent
        );
        if (length >= 1.5 && wallSegments.length < 40) {
            wallSegments.push(draftWall);
            setMessage("Wall added. Each wall crossing applies the configured attenuation.");
        } else if (wallSegments.length >= 40) {
            setMessage("Maximum of 40 wall segments reached.");
        }
        wallStart = null;
        draftWall = null;
        renderWallSegments();
        updateActionButtons(true);
        runSimulation(false);
    } else if (draggingCandidate) {
        draggingCandidate = false;
        candidateRouterPosition = pointerPosition(event);
        renderMapMarkers();
        runSimulation(false);
    }
}

function renderMapMarkers() {
    ["currentSimulationMarkers", "candidateSimulationMarkers"].forEach(id => {
        const layer = document.getElementById(id);
        layer.replaceChildren();
        measuredPoints.forEach(point => {
            addPositionMarker(
                layer,
                point.x_percent,
                point.y_percent,
                "sim-measured-marker",
                point.location_name + " — actual reading " +
                    Number(point.signal_strength).toFixed(0) + "%"
            );
        });
        if (currentRouterPosition) {
            addPositionMarker(
                layer,
                currentRouterPosition.x_percent,
                currentRouterPosition.y_percent,
                "sim-current-marker",
                "Current router"
            );
        }
        if (pendingCurrentRouterPosition) {
            addPositionMarker(
                layer,
                pendingCurrentRouterPosition.x_percent,
                pendingCurrentRouterPosition.y_percent,
                "sim-current-marker pending",
                "Unsaved current router position"
            );
        }
        if (candidateRouterPosition && id === "candidateSimulationMarkers") {
            addPositionMarker(
                layer,
                candidateRouterPosition.x_percent,
                candidateRouterPosition.y_percent,
                "sim-candidate-marker" + (latestBestPosition ? " best" : ""),
                latestBestPosition ? "Best estimated position" : "Virtual router — drag to move"
            );
        }
    });
}

let latestBestPosition = false;

function addPositionMarker(layer, x, y, className, title) {
    const marker = document.createElement("span");
    marker.className = className;
    marker.title = title;
    marker.setAttribute("aria-label", title);
    marker.style.left = x + "%";
    marker.style.top = y + "%";
    layer.appendChild(marker);
}

function renderWallSegments() {
    const allWalls = draftWall ? [...wallSegments, draftWall] : wallSegments;
    ["currentSimulationWalls", "candidateSimulationWalls"].forEach(id => {
        const svg = document.getElementById(id);
        svg.replaceChildren();
        allWalls.forEach(wall => {
            const line = document.createElementNS(
                "http://www.w3.org/2000/svg", "line"
            );
            line.setAttribute("x1", wall.x1_percent);
            line.setAttribute("y1", wall.y1_percent);
            line.setAttribute("x2", wall.x2_percent);
            line.setAttribute("y2", wall.y2_percent);
            line.setAttribute("class", "sim-wall-line");
            svg.appendChild(line);
        });
    });
}

async function runSimulation(findBest) {
    if (!simulatorFloorData) {
        return;
    }
    if (activeSimulationController) {
        activeSimulationController.abort();
    }
    const controller = new AbortController();
    activeSimulationController = controller;
    const requestedFloorId = simulatorFloorId;
    const buttons = [
        document.getElementById("findBestPositionBtn"),
        document.getElementById("simulatePositionBtn")
    ];
    buttons.forEach(button => button.disabled = true);
    setMessage(findBest
        ? "Searching candidate positions across this floor..."
        : "Calculating simulated coverage..."
    );
    try {
        const response = await fetch("/api/router-simulator/simulate", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            signal: controller.signal,
            body: JSON.stringify({
                floor_id: requestedFloorId,
                candidate_position: candidateRouterPosition,
                objective: document.getElementById("simulatorObjective").value,
                walls: wallSegments,
                wall_attenuation: document.getElementById("wallAttenuation").value,
                find_best: findBest
            })
        });
        const data = await response.json();
        if (requestedFloorId !== simulatorFloorId) {
            return;
        }
        if (!response.ok || !data.success) {
            throw new Error(data.message || "Unable to simulate router coverage.");
        }
        latestBestPosition = Boolean(findBest);
        if (findBest) {
            candidateRouterPosition = data.candidate.position;
            renderMapMarkers();
        }
        renderSimulation(data);
        setMessage(findBest
            ? "Best estimated position selected. Drag the virtual router to test another location."
            : "Simulation updated. Actual readings are shown separately from estimated coverage."
        );
    } catch (error) {
        if (error.name !== "AbortError") {
            setMessage(error.message);
            console.error("Router simulation failed:", error);
        }
    } finally {
        if (activeSimulationController === controller) {
            activeSimulationController = null;
            updateActionButtons(Boolean(simulatorFloorData));
            buttons.forEach(button => {
                button.disabled = !simulatorFloorData;
            });
        }
    }
}

function renderSimulation(data) {
    latestSimulationResult = data;
    const current = data.current;
    const candidate = data.candidate;
    document.getElementById("currentSimulationScore").textContent = current
        ? current.coverage_score.toFixed(1) + "% (estimated)"
        : "Mark current router";
    document.getElementById("candidateSimulationScore").textContent =
        candidate.coverage_score.toFixed(1) + "% (estimated)";
    document.getElementById("simulationScoreChange").textContent =
        current && candidate.improvement_over_current != null
            ? (candidate.improvement_over_current > 0 ? "+" : "") +
                candidate.improvement_over_current.toFixed(1) + " points"
            : "Mark current router to compare";
    drawHeatmap(
        document.getElementById("currentSimulationHeatmap"),
        document.getElementById("currentSimulationMap"),
        current ? current.heatmap : null
    );
    drawHeatmap(
        document.getElementById("candidateSimulationHeatmap"),
        document.getElementById("candidateSimulationMap"),
        candidate.heatmap
    );
    document.getElementById("simulatorModelNote").textContent =
        data.model.data_source + ". " + data.model.description + " " +
        data.model.limitations.join(" ");
    document.getElementById("simulatorBestPosition").textContent =
        data.best_position
            ? "Best position for the selected objective: " +
                formatPosition(data.best_position) + " at " +
                data.best_score.toFixed(1) + "% estimated coverage."
            : "";
    renderMapMarkers();
}

function drawHeatmap(canvas, wrapper, cells) {
    const bounds = wrapper.getBoundingClientRect();
    const width = bounds.width;
    const height = bounds.height;
    if (!width || !height) {
        return;
    }
    const ratio = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    canvas.style.width = width + "px";
    canvas.style.height = height + "px";
    const context = canvas.getContext("2d");
    if (!context) {
        return;
    }
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.clearRect(0, 0, width, height);
    if (!cells || !cells.length) {
        return;
    }
    const size = Math.round(Math.sqrt(cells.length));
    const cellWidth = width / size;
    const cellHeight = height / size;
    cells.forEach((cell, index) => {
        const hue = Math.max(0, Math.min(
            120, Number(cell.signal_strength) * 1.2
        ));
        context.fillStyle = "hsla(" + hue + ", 82%, 48%, 0.42)";
        context.fillRect(
            (index % size) * cellWidth,
            Math.floor(index / size) * cellHeight,
            Math.ceil(cellWidth) + 1,
            Math.ceil(cellHeight) + 1
        );
    });
}

function redrawHeatmaps() {
    if (!latestSimulationResult) {
        return;
    }
    drawHeatmap(
        document.getElementById("currentSimulationHeatmap"),
        document.getElementById("currentSimulationMap"),
        latestSimulationResult.current
            ? latestSimulationResult.current.heatmap : null
    );
    drawHeatmap(
        document.getElementById("candidateSimulationHeatmap"),
        document.getElementById("candidateSimulationMap"),
        latestSimulationResult.candidate.heatmap
    );
}

function formatPosition(position) {
    return "X " + Number(position.x_percent).toFixed(1) + "%, Y " +
        Number(position.y_percent).toFixed(1) + "%";
}
