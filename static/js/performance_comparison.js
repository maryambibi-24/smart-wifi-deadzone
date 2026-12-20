let comparisonHistory = [];
let selectedComparisonId = null;

const performanceMetrics = [
    {
        key: "signal_strength",
        difference: "signal_strength",
        label: "Wi-Fi signal strength",
        unit: "%",
        chartLabel: "Signal",
        improvementKey: "improvement_percent"
    },
    {
        key: "average_latency_ms",
        difference: "average_latency_ms",
        label: "Average latency",
        unit: " ms",
        chartLabel: "Latency",
        improvementKey: "improvement_percent"
    },
    {
        key: "packet_loss_percent",
        difference: "packet_loss_percent",
        label: "Packet loss",
        unit: "%",
        chartLabel: "Packet loss",
        improvementKey: "improvement_percent"
    },
    {
        key: "gateway_connected",
        difference: "gateway_connectivity",
        label: "Gateway connectivity",
        statusMetric: true
    },
    {
        key: "internet_connected",
        difference: "internet_connectivity",
        label: "Internet connectivity",
        statusMetric: true
    },
    {
        key: "dns_status",
        difference: "dns_response",
        label: "DNS response status",
        statusMetric: true
    }
];

document.addEventListener("DOMContentLoaded", () => {
    document.getElementById("comparisonFloorSelect").addEventListener(
        "change", loadComparisonHistory
    );
    document.getElementById("saveBaselineBtn").addEventListener(
        "click", saveBaseline
    );
    window.addEventListener("resize", () => {
        const comparison = comparisonHistory.find(
            item => item.id === selectedComparisonId
        );
        if (comparison && comparison.differences) {
            drawPerformanceChart(comparison.differences);
        }
    });
    loadComparisonFloors();
});

async function loadComparisonFloors() {
    const selector = document.getElementById("comparisonFloorSelect");
    try {
        const response = await fetch("/api/floors");
        const data = await response.json();
        if (!response.ok || !data.success) {
            throw new Error(data.message || "Unable to load building floors.");
        }
        selector.replaceChildren();
        (data.floors || []).forEach(floor => {
            selector.add(new Option(floor.floor_name, floor.id));
        });
        if (!data.floors || !data.floors.length) {
            selector.disabled = true;
            document.getElementById("saveBaselineBtn").disabled = true;
            showComparisonMessage(
                "Create a floor before saving performance measurements."
            );
            renderComparisonHistory([]);
            return;
        }

        const preferredFloor = localStorage.getItem("wifiSenseFloorId");
        const validPreferredFloor = data.floors.some(
            floor => String(floor.id) === preferredFloor
        );
        selector.value = validPreferredFloor
            ? preferredFloor
            : String(data.floors[data.floors.length - 1].id);
        document.getElementById("saveBaselineBtn").disabled = false;
        await loadComparisonHistory();
    } catch (error) {
        showComparisonMessage(error.message);
        renderComparisonHistory([]);
    }
}

async function loadComparisonHistory() {
    const floorId = document.getElementById("comparisonFloorSelect").value;
    selectedComparisonId = null;
    document.getElementById("comparisonDetails").hidden = true;
    if (!floorId) {
        renderComparisonHistory([]);
        return;
    }
    try {
        const response = await fetch(
            "/api/performance-comparisons?floor_id=" +
            encodeURIComponent(floorId)
        );
        const data = await response.json();
        if (!response.ok || !data.success) {
            throw new Error(data.message || "Unable to load comparison history.");
        }
        comparisonHistory = data.comparisons || [];
        renderComparisonHistory(comparisonHistory);
    } catch (error) {
        showComparisonMessage(error.message);
        renderComparisonHistory([]);
    }
}

async function saveBaseline() {
    const button = document.getElementById("saveBaselineBtn");
    const floorId = document.getElementById("comparisonFloorSelect").value;
    if (!floorId) {
        showComparisonMessage("Select a floor before capturing a baseline.");
        return;
    }
    button.disabled = true;
    button.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Scanning baseline...';
    showComparisonMessage(
        "Capturing Wi-Fi signal and running connectivity, latency, packet-loss, and DNS checks..."
    );
    try {
        const response = await fetch("/api/performance-comparisons/baseline", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({
                floor_id: floorId,
                title: document.getElementById("comparisonTitle").value.trim()
            })
        });
        const data = await response.json();
        if (!response.ok || !data.success) {
            throw new Error(data.message || "Unable to capture baseline.");
        }
        document.getElementById("comparisonTitle").value = "";
        showComparisonMessage(data.message);
        await loadComparisonHistory();
        selectComparison(data.comparison);
    } catch (error) {
        showComparisonMessage(error.message);
        console.error("Baseline capture failed:", error);
    } finally {
        button.disabled = false;
        button.innerHTML = '<i class="fa-solid fa-flag"></i> Capture Baseline';
    }
}

async function captureAfter(comparisonId, button) {
    const originalText = button.textContent;
    button.disabled = true;
    button.textContent = "Scanning...";
    showComparisonMessage(
        "Capturing after-improvement measurements. Keep the network idle during the scan if possible..."
    );
    try {
        const response = await fetch(
            "/api/performance-comparisons/" + comparisonId + "/after",
            {method: "POST"}
        );
        const data = await response.json();
        if (!response.ok || !data.success) {
            throw new Error(data.message || "Unable to capture after measurements.");
        }
        showComparisonMessage(data.message);
        await loadComparisonHistory();
        selectComparison(data.comparison);
    } catch (error) {
        showComparisonMessage(error.message);
        console.error("After-improvement capture failed:", error);
    } finally {
        button.disabled = false;
        button.textContent = originalText;
    }
}

function renderComparisonHistory(comparisons) {
    const body = document.getElementById("comparisonHistory");
    body.replaceChildren();
    if (!comparisons.length) {
        const row = body.insertRow();
        const cell = row.insertCell();
        cell.colSpan = 6;
        cell.textContent = "No performance comparisons saved for this floor yet.";
        return;
    }

    comparisons.forEach(comparison => {
        const row = body.insertRow();
        row.insertCell().textContent = comparison.title;
        row.insertCell().textContent = comparison.baseline
            ? comparison.baseline.captured_at : "--";
        row.insertCell().textContent = comparison.after
            ? comparison.after.captured_at : "Waiting for scan";
        row.insertCell().textContent = formatSignalChange(comparison);
        row.insertCell().textContent = comparison.after
            ? overallStatus(comparison.differences)
            : "Baseline only";

        const actions = row.insertCell();
        const view = document.createElement("button");
        view.type = "button";
        view.className = "cancel-button performance-history-action";
        view.textContent = "View";
        view.addEventListener("click", () => selectComparison(comparison));
        actions.appendChild(view);
        if (!comparison.after) {
            const after = document.createElement("button");
            after.type = "button";
            after.className = "scan-button performance-history-action";
            after.textContent = "Capture After";
            after.addEventListener("click", () =>
                captureAfter(comparison.id, after)
            );
            actions.appendChild(after);
        }
    });
}

function selectComparison(comparison) {
    if (!comparison) {
        return;
    }
    selectedComparisonId = comparison.id;
    const details = document.getElementById("comparisonDetails");
    details.hidden = false;
    document.getElementById("comparisonHeading").textContent =
        comparison.title + " — " + comparison.floor_name;
    document.getElementById("comparisonTimestamps").textContent =
        "Baseline: " + (comparison.baseline
            ? comparison.baseline.captured_at : "unavailable") +
        " | After: " + (comparison.after
            ? comparison.after.captured_at : "not captured yet");
    const status = document.getElementById("comparisonStatus");
    status.textContent = comparison.after
        ? overallStatus(comparison.differences)
        : "Baseline only";
    status.className = "connection-badge performance-status-" +
        status.textContent.toLowerCase().replace(/\s+/g, "-");
    renderMetricCards(comparison);
    const chartSection = document.getElementById("performanceChartSection");
    chartSection.hidden = !comparison.differences;
    if (comparison.differences) {
        drawPerformanceChart(comparison.differences);
    }
    details.scrollIntoView({behavior: "smooth", block: "start"});
}

function renderMetricCards(comparison) {
    const container = document.getElementById("comparisonMetrics");
    container.replaceChildren();
    performanceMetrics.forEach(metric => {
        const before = comparison.baseline
            ? comparison.baseline[metric.key] : null;
        const after = comparison.after
            ? comparison.after[metric.key] : null;
        const difference = comparison.differences
            ? comparison.differences[metric.difference] : null;

        const card = document.createElement("article");
        const metricStatus = difference
            ? difference.status
            : comparison.after ? "unavailable" : "pending";
        card.className = "performance-metric-card performance-status-" +
            metricStatus;

        const heading = document.createElement("h4");
        heading.textContent = metric.label;
        const values = document.createElement("p");
        values.className = "performance-values";
        values.textContent = formatMetricValue(metric, before) + " → " +
            (comparison.after
                ? formatMetricValue(metric, after)
                : "Waiting for after scan");
        const change = document.createElement("strong");
        change.textContent = difference
            ? formatDifference(metric, difference)
            : comparison.after ? "Not available in both scans" : "Baseline saved";
        const indicator = document.createElement("span");
        indicator.className = "performance-status-label";
        indicator.textContent = metricStatus.replace("_", " ");
        card.append(heading, values, change, indicator);
        container.appendChild(card);
    });
}

function formatMetricValue(metric, value) {
    if (value == null) {
        return "Unavailable";
    }
    if (metric.key === "gateway_connected" || metric.key === "internet_connected") {
        return value ? "Connected" : "Not connected";
    }
    if (metric.key === "dns_status") {
        return String(value);
    }
    return Number(value).toFixed(1) + metric.unit;
}

function formatDifference(metric, difference) {
    if (difference.status === "unavailable") {
        return "Not available in both scans";
    }
    if (metric.statusMetric) {
        return difference.status === "unchanged"
            ? "No change"
            : difference.status === "improved"
                ? "Recovered"
                : difference.status === "worsened"
                    ? "Lost connectivity"
                    : "Status changed";
    }
    const delta = Number(difference.change);
    const signedDelta = (delta > 0 ? "+" : "") + delta.toFixed(1) + metric.unit;
    const percent = difference.improvement_percent == null
        ? ""
        : " (" + (difference.improvement_percent > 0 ? "+" : "") +
            difference.improvement_percent.toFixed(1) + "% improvement)";
    return signedDelta + percent;
}

function overallStatus(differences) {
    if (!differences) {
        return "Baseline only";
    }
    const statuses = Object.values(differences)
        .map(item => item.status)
        .filter(status => status !== "unavailable" && status !== "unchanged");
    const improved = statuses.includes("improved");
    const worsened = statuses.includes("worsened");
    if (improved && worsened) {
        return "Mixed";
    }
    if (improved) {
        return "Improved";
    }
    if (worsened) {
        return "Worsened";
    }
    if (statuses.includes("changed")) {
        return "Changed";
    }
    if (Object.values(differences).every(
        item => item.status === "unavailable"
    )) {
        return "Insufficient data";
    }
    return "No change";
}

function formatSignalChange(comparison) {
    const signal = comparison.differences &&
        comparison.differences.signal_strength;
    if (!signal || signal.status === "unavailable") {
        return "--";
    }
    const change = Number(signal.change);
    return (change > 0 ? "+" : "") + change.toFixed(1) + " points";
}

function drawPerformanceChart(differences) {
    const canvas = document.getElementById("performanceComparisonChart");
    const bounds = canvas.getBoundingClientRect();
    const ratio = window.devicePixelRatio || 1;
    const width = Math.max(bounds.width, 320);
    const height = 250;
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    canvas.style.width = "100%";
    canvas.style.height = height + "px";
    const context = canvas.getContext("2d");
    if (!context) {
        return;
    }
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.clearRect(0, 0, width, height);

    const values = performanceMetrics.slice(0, 3).map(metric => ({
        label: metric.chartLabel,
        value: differences[metric.difference].improvement_percent
    }));
    const maximum = Math.max(
        10,
        ...values.map(item => Math.abs(item.value || 0))
    );
    const centerY = 108;
    const usableWidth = width - 80;
    context.strokeStyle = "#94a3b8";
    context.beginPath();
    context.moveTo(40, centerY);
    context.lineTo(width - 40, centerY);
    context.stroke();
    context.font = "12px Arial";
    context.textAlign = "left";
    context.fillStyle = "#64748b";
    context.fillText("Worse", 40, 26);
    context.textAlign = "right";
    context.fillText("Better", width - 40, 26);

    values.forEach((item, index) => {
        const y = 55 + index * 62;
        const value = item.value == null ? 0 : item.value;
        const barWidth = Math.abs(value) / maximum * (usableWidth / 2);
        const barX = value >= 0 ? width / 2 : width / 2 - barWidth;
        context.fillStyle = item.value == null
            ? "#cbd5e1" : value >= 0 ? "#16a34a" : "#dc2626";
        context.fillRect(barX, y, Math.max(barWidth, 2), 20);
        context.textAlign = "left";
        context.fillStyle = "#334155";
        context.fillText(item.label, 4, y + 15);
        context.textAlign = value >= 0 ? "left" : "right";
        context.fillText(
            item.value == null ? "Unavailable"
                : (value > 0 ? "+" : "") + value.toFixed(1) + "%",
            value >= 0 ? barX + barWidth + 5 : barX - 5,
            y + 15
        );
    });
}

function showComparisonMessage(message) {
    document.getElementById("comparisonMessage").textContent = message;
}
