
let selectedLocation = null;
let savedPoints = [];

// ==========================================
// LOAD FLOOR PLAN WHEN PAGE OPENS
// ==========================================

document.addEventListener("DOMContentLoaded", () => {
    loadFloorplan();
});


// ==========================================
// UPLOAD FLOOR PLAN
// ==========================================

async function uploadFloorplan() {

    const input = document.getElementById("floorplanInput");
    const message = document.getElementById("uploadMessage");
    const button = document.getElementById("uploadBtn");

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

    button.disabled = true;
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

        await loadFloorplan();

    } catch (error) {

        message.textContent = "Floor plan upload failed.";
        console.error("Upload error:", error);

    } finally {

        button.disabled = false;
        button.textContent = "Upload Floor Plan";

    }
}


// ==========================================
// LOAD FLOOR PLAN AND SAVED LOCATIONS
// ==========================================

async function loadFloorplan() {

    try {

        const response = await fetch("/api/floorplan");
        const data = await response.json();

        const emptyMap = document.getElementById("emptyMap");
        const wrapper = document.getElementById("floorplanWrapper");
        const image = document.getElementById("floorplanImage");
        const status = document.getElementById("mapStatus");

        if (!data.success || !data.uploaded) {

            emptyMap.hidden = false;
            wrapper.hidden = true;

            status.textContent = "No Floor Plan";

            savedPoints = [];

            renderLocationsTable();

            return;
        }

        emptyMap.hidden = true;
        wrapper.hidden = false;

        status.textContent = "Floor Plan Loaded";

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

                y_percent: selectedLocation.y_percent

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

        const response = await fetch("/api/heatmap");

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
