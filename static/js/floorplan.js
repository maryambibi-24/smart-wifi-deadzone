
let selectedLocation = null;
let savedPoints = [];
let currentFloorId = null;

// ==========================================
// LOAD FLOOR PLAN WHEN PAGE OPENS
// ==========================================

document.addEventListener("DOMContentLoaded", () => {
    loadFloorList();
});


// ==========================================
// UPLOAD FLOOR PLAN
// ==========================================

async function uploadFloorplan(replaceSelected) {

    const input = document.getElementById("floorplanInput");
    const message = document.getElementById("uploadMessage");
    const button = document.getElementById(
        replaceSelected ? "replaceFloorplanBtn" : "uploadBtn"
    );

    const file = input.files[0];

    if (!file) {
        message.textContent = "Please select a floor plan image.";
        return;
    }

    const allowedTypes = ["image/png", "image/jpeg"];

    if (!allowedTypes.includes(file.type)) {
        message.textContent = "Only PNG, JPG and JPEG images are allowed.";
        return;
    }

    if (file.size > 10 * 1024 * 1024) {
        message.textContent = "File size must not exceed 10 MB.";
        return;
    }

    const formData = new FormData();
    formData.append("floorplan", file);
    if (replaceSelected) {
        if (!currentFloorId) {
            message.textContent = "Select a floor before replacing its plan.";
            return;
        }
        formData.append("floor_id", currentFloorId);
    } else {
        const floorName = document.getElementById("newFloorName").value.trim();
        if (!floorName) {
            message.textContent = "Enter a name for the new floor.";
            return;
        }
        formData.append("floor_name", floorName);
    }

    button.disabled = true;
    const originalText = button.textContent;
    button.textContent = "Uploading...";

    try {

        const response = await fetch("/api/floorplan/upload", {
            method: "POST",
            body: formData
        });

        const data = await response.json();

        if (!response.ok || !data.success) {
            message.textContent = data.message || "Upload failed.";
            return;
        }

        message.textContent = data.message;
        input.value = "";
        document.getElementById("newFloorName").value = "";
        currentFloorId = String(data.floor_id);
        localStorage.setItem("wifiSenseFloorId", currentFloorId);

        await loadFloorList();
        await loadFloorplan();

    } catch (error) {

        message.textContent = "Floor plan upload failed.";
        console.error("Upload error:", error);

    } finally {

        button.disabled = false;
        button.textContent = originalText;

    }
}

async function loadFloorList() {
    const select = document.getElementById("coverageFloorSelect");
    try {
        const response = await fetch("/api/floors");
        const data = await response.json();
        if (!response.ok || !data.success) {
            throw new Error(data.message || "Unable to load floors.");
        }
        select.innerHTML = "";
        if (data.floors.length === 0) {
            select.add(new Option("No floors created", ""));
            currentFloorId = null;
        } else {
            data.floors.forEach(floor => {
                const option = new Option(floor.floor_name, floor.id);
                if (!floor.filename) option.textContent += " (plan needed)";
                select.add(option);
            });
            const savedId = localStorage.getItem("wifiSenseFloorId");
            currentFloorId = data.floors.some(floor => String(floor.id) === savedId)
                ? savedId : String(data.floors[data.floors.length - 1].id);
            select.value = currentFloorId;
            localStorage.setItem("wifiSenseFloorId", currentFloorId);
        }
        await loadFloorplan();
    } catch (error) {
        document.getElementById("uploadMessage").textContent = error.message;
        console.error("Floor list loading failed:", error);
    }
}

async function createFloor() {
    const input = document.getElementById("newFloorName");
    const message = document.getElementById("uploadMessage");
    const floorName = input.value.trim();
    if (!floorName) {
        message.textContent = "Enter a name for the new floor.";
        return;
    }
    try {
        const response = await fetch("/api/floors", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({floor_name: floorName})
        });
        const data = await response.json();
        if (!response.ok || !data.success) {
            throw new Error(data.message || "Unable to create floor.");
        }
        currentFloorId = String(data.floor.id);
        localStorage.setItem("wifiSenseFloorId", currentFloorId);
        input.value = "";
        message.textContent = "Floor created. Upload a floor plan image to continue.";
        await loadFloorList();
    } catch (error) {
        message.textContent = error.message;
    }
}

async function renameFloor() {
    if (!currentFloorId) return;
    const currentName = document.getElementById("coverageFloorSelect")
        .selectedOptions[0].textContent.replace(" (plan needed)", "");
    const floorName = window.prompt("Enter a new floor name:", currentName);
    if (floorName === null) return;
    try {
        const response = await fetch("/api/floors/" + currentFloorId, {
            method: "PATCH",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({floor_name: floorName.trim()})
        });
        const data = await response.json();
        if (!response.ok || !data.success) {
            throw new Error(data.message || "Unable to rename floor.");
        }
        await loadFloorList();
    } catch (error) {
        document.getElementById("uploadMessage").textContent = error.message;
    }
}

async function deleteFloor() {
    if (!currentFloorId) return;
    if (!window.confirm("Delete this floor and all of its measurements and diagnostics?")) return;
    try {
        const response = await fetch("/api/floors/" + currentFloorId, {
            method: "DELETE"
        });
        const data = await response.json();
        if (!response.ok || !data.success) {
            throw new Error(data.message || "Unable to delete floor.");
        }
        localStorage.removeItem("wifiSenseFloorId");
        selectedLocation = null;
        document.getElementById("locationPanel").hidden = true;
        document.getElementById("heatmapWrapper").hidden = true;
        await loadFloorList();
    } catch (error) {
        document.getElementById("uploadMessage").textContent = error.message;
    }
}

document.getElementById("coverageFloorSelect").addEventListener("change", event => {
    currentFloorId = event.target.value || null;
    if (currentFloorId) localStorage.setItem("wifiSenseFloorId", currentFloorId);
    else localStorage.removeItem("wifiSenseFloorId");
    selectedLocation = null;
    document.getElementById("locationPanel").hidden = true;
    document.getElementById("heatmapWrapper").hidden = true;
    loadFloorplan();
});
document.getElementById("createFloorBtn").addEventListener("click", createFloor);
document.getElementById("renameFloorBtn").addEventListener("click", renameFloor);
document.getElementById("deleteFloorBtn").addEventListener("click", deleteFloor);


// ==========================================
// LOAD FLOOR PLAN AND SAVED LOCATIONS
// ==========================================

async function loadFloorplan() {

    try {

        const suffix = currentFloorId
            ? "?floor_id=" + encodeURIComponent(currentFloorId) : "";
        const response = await fetch("/api/floorplan" + suffix);
        const data = await response.json();

        const emptyMap = document.getElementById("emptyMap");
        const wrapper = document.getElementById("floorplanWrapper");
        const image = document.getElementById("floorplanImage");
        const status = document.getElementById("mapStatus");

        if (!data.success || !data.uploaded) {

            emptyMap.hidden = false;
            wrapper.hidden = true;

            status.textContent = data.floor_name || "No Floor Plan";

            savedPoints = [];

            renderLocationsTable();

            return;
        }

        emptyMap.hidden = true;
        wrapper.hidden = false;

        status.textContent = data.floor_name + " Loaded";

        savedPoints = data.points || [];

        image.onload = () => {
            renderMarkers();
        };

        image.src = data.image_url;

        if (image.complete && image.naturalWidth > 0) {
            renderMarkers();
        }

        renderLocationsTable();

    } catch (error) {

        console.error("Floor plan loading error:", error);

    }
}


// ==========================================
// SELECT MEASUREMENT LOCATION
// ==========================================

document.getElementById("floorplanWrapper").addEventListener(
    "click",
    function(event) {

        if (event.target.closest(".map-marker")) {
            return;
        }

        const rect = this.getBoundingClientRect();

        const x = ((event.clientX - rect.left) / rect.width) * 100;
        const y = ((event.clientY - rect.top) / rect.height) * 100;

        selectedLocation = {
            x_percent: Number(x.toFixed(2)),
            y_percent: Number(y.toFixed(2))
        };

        document.getElementById("selectedX").textContent =
            selectedLocation.x_percent + "%";

        document.getElementById("selectedY").textContent =
            selectedLocation.y_percent + "%";

        document.getElementById("locationName").value = "";

        document.getElementById("pointMessage").textContent = "";

        document.getElementById("locationPanel").hidden = false;

        document.getElementById("locationName").focus();

        renderMarkers();

    }
);


// ==========================================
// DISPLAY SAVED LOCATION MARKERS
// ==========================================

function renderMarkers() {

    const layer = document.getElementById("markersLayer");

    layer.innerHTML = "";

    savedPoints.forEach(point => {

        const marker = document.createElement("button");

        marker.type = "button";
        marker.className = "map-marker";

        marker.style.left = point.x_percent + "%";
        marker.style.top = point.y_percent + "%";

        marker.title =
            point.location_name + " - " +
            (point.signal_strength ?? "No reading") + "%";

        const signal = Number(point.signal_strength);

        if (Number.isNaN(signal)) {
            marker.classList.add("unknown");
        } else if (signal >= 70) {
            marker.classList.add("strong");
        } else if (signal >= 40) {
            marker.classList.add("moderate");
        } else {
            marker.classList.add("weak");
        }

        marker.textContent = "!";

        marker.addEventListener("click", event => {

            event.stopPropagation();

            const reading = point.signal_strength === null
                ? "No reading"
                : point.signal_strength + "%";

            document.getElementById("pointMessage").textContent =
                point.location_name + " | Signal: " + reading;

            document.getElementById("locationPanel").hidden = false;

        });

        layer.appendChild(marker);

    });

    // Display currently selected location

    if (selectedLocation) {

        const preview = document.createElement("div");

        preview.className = "selected-marker";

        preview.style.left =
            selectedLocation.x_percent + "%";

        preview.style.top =
            selectedLocation.y_percent + "%";

        layer.appendChild(preview);

    }

}


// ==========================================
// SAVE LOCATION AND COLLECT WIFI READING
// ==========================================

async function saveLocation() {

    if (!selectedLocation) {
        alert("Please select a location on the floor plan.");
        return;
    }

    const name = document.getElementById("locationName").value.trim();

    const message = document.getElementById("pointMessage");

    const button = document.getElementById("savePointBtn");

    if (!name) {
        message.textContent = "Please enter a location name.";
        return;
    }

    button.disabled = true;

    button.innerHTML =
        '<i class="fa-solid fa-spinner fa-spin"></i> Scanning...';

    message.textContent =
        "Collecting Wi-Fi signal information. Please wait...";

    try {

        const response = await fetch("/api/floorplan/add-point", {

            method: "POST",

            headers: {
                "Content-Type": "application/json"
            },

            body: JSON.stringify({

                location_name: name,

                x_percent: selectedLocation.x_percent,

                y_percent: selectedLocation.y_percent,

                floor_id: currentFloorId

            })

        });

        const data = await response.json();

        if (!response.ok || !data.success) {

            message.textContent = data.message || "Unable to save location.";

            return;

        }

        message.textContent =
            data.message + " Signal: " +
            data.point.signal_strength + "%";

        selectedLocation = null;

        document.getElementById("locationName").value = "";

        document.getElementById("locationPanel").hidden = true;

        await loadFloorplan();

    } catch (error) {

        message.textContent = "Unable to save location.";

        console.error("Save location error:", error);

    } finally {

        button.disabled = false;

        button.innerHTML =
            '<i class="fa-solid fa-wifi"></i> Scan & Save Location';

    }

}


// ==========================================
// CANCEL LOCATION SELECTION
// ==========================================

function cancelLocation() {

    selectedLocation = null;

    document.getElementById("locationPanel").hidden = true;

    renderMarkers();

}


// ==========================================
// DISPLAY SAVED LOCATIONS TABLE
// ==========================================

function renderLocationsTable() {

    const table = document.getElementById("locationsTable");

    table.innerHTML = "";

    if (savedPoints.length === 0) {

        const row = document.createElement("tr");

        const cell = document.createElement("td");

        cell.colSpan = 5;
        cell.textContent = "No locations saved yet.";

        row.appendChild(cell);
        table.appendChild(row);

        return;
    }

    savedPoints.forEach(point => {

        const row = document.createElement("tr");

        const values = [

            point.location_name,

            point.signal_strength === null
                ? "No reading"
                : point.signal_strength + "%",

            point.x_percent + "%",

            point.y_percent + "%",

            getSignalStatus(point.signal_strength)

        ];

        values.forEach((value, index) => {

            const cell = document.createElement("td");

            cell.textContent = value;

            if (index === 4) {

                const signal = Number(point.signal_strength);

                cell.className =
                    Number.isNaN(signal) ? "status-unknown" :
                    signal >= 70 ? "status-strong" :
                    signal >= 40 ? "status-moderate" :
                    "status-weak";

            }

            row.appendChild(cell);

        });

        table.appendChild(row);

    });

}


// ==========================================
// SIGNAL CLASSIFICATION
// ==========================================

function getSignalStatus(signal) {

    if (signal === null || signal === undefined) {
        return "Not Available";
    }

    if (signal >= 70) {
        return "Strong";
    }

    if (signal >= 40) {
        return "Moderate";
    }

    return "Weak";

}


// ==========================================
// PHASE 5: GENERATE WIFI COVERAGE HEATMAP
// ==========================================

async function generateHeatmap() {

    const button = document.getElementById("generateHeatmapBtn");

    const message = document.getElementById("heatmapMessage");

    const sourceImage = document.getElementById("floorplanImage");

    const wrapper = document.getElementById("heatmapWrapper");

    const heatmapImage = document.getElementById("heatmapFloorplan");

    const canvas = document.getElementById("heatmapCanvas");

    if (!sourceImage.complete || !sourceImage.naturalWidth) {

        message.textContent = "Please upload a floor plan first.";

        return;

    }

    button.disabled = true;
    button.textContent = "Generating Heatmap...";

    message.textContent = "Calculating Wi-Fi coverage...";

    try {

        const suffix = currentFloorId
            ? "?floor_id=" + encodeURIComponent(currentFloorId) : "";
        const response = await fetch("/api/heatmap" + suffix);

        const data = await response.json();

        if (!response.ok || !data.success) {

            throw new Error(
                data.message || "Heatmap generation failed."
            );

        }

        if (!Array.isArray(data.heatmap) || data.heatmap.length === 0) {

            throw new Error("No heatmap data received.");

        }

        if (!data.grid_size || data.grid_size < 2) {

            throw new Error("Invalid heatmap grid size.");

        }

        wrapper.hidden = false;

        let hasDrawn = false;

        function displayHeatmap() {

            if (hasDrawn) {
                return;
            }

            if (!heatmapImage.naturalWidth) {
                return;
            }

            hasDrawn = true;

            drawHeatmap(
                data.heatmap,
                data.grid_size,
                canvas,
                heatmapImage
            );

            message.textContent =
                "Heatmap generated using " +
                data.measurement_count +
                " actual measurement locations.";

        }

        heatmapImage.onload = displayHeatmap;

        heatmapImage.onerror = () => {

            message.textContent =
                "Unable to load the floor plan image.";

        };

        heatmapImage.src = sourceImage.src;

        // Handle cached image

        if (
            heatmapImage.complete &&
            heatmapImage.naturalWidth > 0
        ) {

            displayHeatmap();

        }

    } catch (error) {

        console.error("Heatmap error:", error);

        message.textContent = error.message;

    } finally {

        button.disabled = false;
        button.textContent = "Generate Heatmap";

    }

}


// ==========================================
// DRAW ESTIMATED WIFI COVERAGE ON CANVAS
// ==========================================

function drawHeatmap(points, gridSize, canvas, image) {

    const context = canvas.getContext("2d");

    if (!context) {

        console.error("Unable to create canvas drawing context.");

        return;

    }

    const width = image.naturalWidth;
    const height = image.naturalHeight;

    if (!width || !height) {

        console.error("Floor plan image dimensions are unavailable.");

        return;

    }

    canvas.width = width;
    canvas.height = height;

    const cellWidth = width / (gridSize - 1);
    const cellHeight = height / (gridSize - 1);

    context.clearRect(0, 0, width, height);

    points.forEach(point => {

        const x = (Number(point.x) / 100) * width;

        const y = (Number(point.y) / 100) * height;

        const signal = Number(point.signal_strength);

        if (!Number.isFinite(signal)) {
            return;
        }

        context.fillStyle = getHeatmapColor(signal);

        context.globalAlpha = 0.48;

        const left = Math.max(0, x - cellWidth / 2);

        const top = Math.max(0, y - cellHeight / 2);

        const right = Math.min(width, x + cellWidth / 2);

        const bottom = Math.min(height, y + cellHeight / 2);

        context.fillRect(
            left,
            top,
            right - left,
            bottom - top
        );

    });

    context.globalAlpha = 1;

    console.log("Heatmap drawn successfully.");

}


// ==========================================
// GET HEATMAP COLOR BASED ON SIGNAL STRENGTH
// ==========================================

function getHeatmapColor(signal) {

    if (signal >= 80) {
        return "#00a651";
    }

    if (signal >= 60) {
        return "#8bc34a";
    }

    if (signal >= 40) {
        return "#ffeb3b";
    }

    if (signal >= 20) {
        return "#ff9800";
    }

    return "#f44336";

}
