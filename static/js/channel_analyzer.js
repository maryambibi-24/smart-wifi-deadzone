let displayedChannelAnalysis = null;
let displayedChannelNetworks = [];

async function scanNearbyNetworks() {
    const button = document.getElementById("nearbyScanBtn");
    const message = document.getElementById("interferenceMessage");
    button.disabled = true;
    button.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Scanning...';
    message.textContent = "Scanning nearby wireless networks...";

    try {
        const response = await fetch("/api/wifi/interference/scan", {
            method: "POST"
        });
        const data = await response.json();
        if (!response.ok || !data.success) {
            throw new Error(data.message || "Nearby Wi-Fi scan failed.");
        }
        renderChannelAnalysis(data.analysis, data.networks);
        message.textContent =
            "Scan saved at " + data.created_at + " (" +
            data.analysis.network_count + " networks detected).";
        await loadChannelHistory(false);
    } catch (error) {
        message.textContent = error.message;
        console.error("Nearby Wi-Fi scan failed:", error);
    } finally {
        button.disabled = false;
        button.innerHTML =
            '<i class="fa-solid fa-tower-broadcast"></i> Scan Nearby Networks';
    }
}

function renderChannelAnalysis(analysis, networks) {
    displayedChannelAnalysis = analysis;
    displayedChannelNetworks = networks || [];
    document.getElementById("interferenceEmpty").hidden = true;
    document.getElementById("interferenceResults").hidden = false;
    document.getElementById("interferenceSummary").textContent =
        analysis.network_count + " nearby network" +
        (analysis.network_count === 1 ? "" : "s") + " detected";

    const current = analysis.current_network;
    document.getElementById("currentChannelInfo").textContent = current
        ? "Connected network: " + (current.ssid || "Hidden network") +
            " on " + current.band + " channel " + current.channel
        : "No connected Wi-Fi channel could be identified.";
    document.getElementById("channelMethodNote").textContent =
        analysis.method_note + " " + analysis.recommendation_note;

    renderRecommendations(analysis.recommendations || []);
    renderChannelDistribution(analysis.channel_distribution || []);
    renderNearbyNetworks(displayedChannelNetworks);
    populateChannelBands(analysis.bands || []);
    drawChannelChart();
}

function renderRecommendations(recommendations) {
    const container = document.getElementById("channelRecommendations");
    container.innerHTML = "";
    if (recommendations.length === 0) {
        const empty = document.createElement("p");
        empty.className = "small-label";
        empty.textContent =
            "No channel alternatives could be ranked for the detected bands.";
        container.appendChild(empty);
        return;
    }
    const title = document.createElement("h4");
    title.textContent = "Channels to test";
    container.appendChild(title);
    recommendations.forEach(item => {
        const card = document.createElement("div");
        card.className = "channel-recommendation";
        const heading = document.createElement("strong");
        heading.textContent = item.band + " - Channel " + item.channel;
        const detail = document.createElement("span");
        detail.textContent = item.congestion_level +
            " estimated congestion (" + item.congestion_score + "/100)";
        card.append(heading, detail);
        container.appendChild(card);
    });
}

function renderChannelDistribution(channels) {
    const body = document.getElementById("channelDistribution");
    body.innerHTML = "";
    if (channels.length === 0) {
        const row = body.insertRow();
        const cell = row.insertCell();
        cell.colSpan = 5;
        cell.textContent = "No channels were reported by this scan.";
        return;
    }
    channels.forEach(item => {
        const row = body.insertRow();
        [
            item.band,
            item.channel,
            item.network_count,
            item.overlapping_network_count,
            item.congestion_level + " (" + item.congestion_score + "/100)"
        ].forEach(value => {
            const cell = row.insertCell();
            cell.textContent = value;
        });
        row.cells[4].classList.add(
            "congestion-" + item.congestion_level.toLowerCase()
        );
    });
}

function renderNearbyNetworks(networks) {
    const body = document.getElementById("nearbyNetworks");
    body.innerHTML = "";
    if (networks.length === 0) {
        const row = body.insertRow();
        const cell = row.insertCell();
        cell.colSpan = 6;
        cell.textContent = "No nearby access points were detected.";
        return;
    }
    networks.forEach(network => {
        const row = body.insertRow();
        const ssid = network.ssid || "Hidden network";
        [
            ssid + (network.is_current ? " (connected)" : ""),
            network.bssid,
            network.signal_strength == null
                ? "--" : network.signal_strength + "%",
            network.band,
            network.channel == null ? "--" : network.channel,
            network.frequency_mhz == null
                ? "--" : network.frequency_mhz + " MHz",
        ].forEach(value => {
            const cell = row.insertCell();
            cell.textContent = value;
        });
    });
}

function populateChannelBands(bands) {
    const select = document.getElementById("channelBandSelect");
    const previousBand = select.value;
    select.innerHTML = "";
    bands.forEach(band => select.add(new Option(band, band)));
    if (bands.includes(previousBand)) {
        select.value = previousBand;
    } else if (bands.length > 0) {
        select.value = bands[0];
    }
}

function drawChannelChart() {
    if (!displayedChannelAnalysis) return;
    const band = document.getElementById("channelBandSelect").value;
    const channels = displayedChannelAnalysis.channel_distribution.filter(
        item => item.band === band
    );
    const canvas = document.getElementById("channelChart");
    const context = canvas.getContext("2d");
    if (!context) return;

    const bounds = canvas.getBoundingClientRect();
    const ratio = window.devicePixelRatio || 1;
    const width = Math.max(bounds.width, 320);
    const height = 300;
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.clearRect(0, 0, width, height);
    if (channels.length === 0) {
        context.fillStyle = "#64748b";
        context.font = "14px Arial";
        context.fillText("No channel data for this band.", 20, 35);
        return;
    }

    const margin = {top: 22, right: 16, bottom: 42, left: 44};
    const chartWidth = width - margin.left - margin.right;
    const chartHeight = height - margin.top - margin.bottom;
    context.font = "11px Arial";
    context.textAlign = "right";
    context.textBaseline = "middle";
    for (let tick = 0; tick <= 100; tick += 25) {
        const y = margin.top + chartHeight * (1 - tick / 100);
        context.strokeStyle = "#e2e8f0";
        context.beginPath();
        context.moveTo(margin.left, y);
        context.lineTo(width - margin.right, y);
        context.stroke();
        context.fillStyle = "#64748b";
        context.fillText(String(tick), margin.left - 8, y);
    }

    const slot = chartWidth / channels.length;
    const barWidth = Math.max(3, slot * 0.62);
    channels.forEach((item, index) => {
        const barHeight = chartHeight * item.congestion_score / 100;
        const x = margin.left + index * slot + (slot - barWidth) / 2;
        const y = margin.top + chartHeight - barHeight;
        context.fillStyle = item.congestion_level === "High" ? "#dc2626" :
            item.congestion_level === "Moderate" ? "#f59e0b" : "#16a34a";
        context.fillRect(x, y, barWidth, barHeight);
        context.fillStyle = "#334155";
        context.textAlign = "center";
        context.textBaseline = "top";
        context.fillText(String(item.channel), x + barWidth / 2, height - 31);
        if (slot >= 24) {
            context.fillStyle = "#64748b";
            context.fillText(
                String(item.network_count) + " AP",
                x + barWidth / 2,
                Math.max(margin.top + 2, y - 14)
            );
        }
    });
    context.fillStyle = "#64748b";
    context.textAlign = "center";
    context.textBaseline = "bottom";
    context.fillText("Channel", width / 2, height - 2);
}

async function loadChannelHistory(showLatest) {
    const body = document.getElementById("channelHistory");
    try {
        const response = await fetch("/api/wifi/interference/history");
        const data = await response.json();
        if (!response.ok || !data.success) {
            throw new Error(data.message || "Unable to load scan history.");
        }
        body.innerHTML = "";
        if (data.history.length === 0) {
            const row = body.insertRow();
            const cell = row.insertCell();
            cell.colSpan = 4;
            cell.textContent = "No channel scans saved yet.";
            return;
        }
        data.history.forEach(scan => {
            const row = body.insertRow();
            row.insertCell().textContent = scan.created_at;
            row.insertCell().textContent = scan.network_count;
            row.insertCell().textContent =
                (scan.analysis.recommendations || []).slice(0, 3).map(item =>
                    item.band + " ch " + item.channel
                ).join(", ") || "No recommendations";
            const action = row.insertCell();
            const button = document.createElement("button");
            button.type = "button";
            button.className = "cancel-button";
            button.textContent = "View";
            button.addEventListener("click", () => {
                renderChannelAnalysis(scan.analysis, scan.networks);
                document.getElementById("interferenceMessage").textContent =
                    "Showing saved scan from " + scan.created_at + ".";
            });
            action.appendChild(button);
        });
        if (showLatest && !displayedChannelAnalysis) {
            const latest = data.history[0];
            renderChannelAnalysis(latest.analysis, latest.networks);
            document.getElementById("interferenceMessage").textContent =
                "Showing latest saved scan from " + latest.created_at + ".";
        }
    } catch (error) {
        const row = body.insertRow();
        row.insertCell().colSpan = 4;
        row.cells[0].textContent = error.message;
        console.error("Channel scan history failed:", error);
    }
}

async function clearChannelHistory() {
    if (!window.confirm("Clear all saved channel scan history for this project?")) {
        return;
    }

    const button = document.getElementById("clearChannelHistoryBtn");
    const message = document.getElementById("interferenceMessage");
    button.disabled = true;
    try {
        const response = await fetch("/api/wifi/interference/history", {
            method: "DELETE"
        });
        const data = await response.json();
        if (!response.ok || !data.success) {
            throw new Error(data.message || "Unable to clear channel scan history.");
        }

        displayedChannelAnalysis = null;
        displayedChannelNetworks = [];
        document.getElementById("interferenceResults").hidden = true;
        document.getElementById("interferenceEmpty").hidden = false;
        await loadChannelHistory(false);
        message.textContent =
            "Cleared " + data.deleted_scans + " saved channel scan" +
            (data.deleted_scans === 1 ? "." : "s.");
    } catch (error) {
        message.textContent = error.message;
        console.error("Clearing channel scan history failed:", error);
    } finally {
        button.disabled = false;
    }
}

document.getElementById("channelBandSelect").addEventListener(
    "change", drawChannelChart
);
window.addEventListener("resize", drawChannelChart);
document.addEventListener("DOMContentLoaded", () => loadChannelHistory(true));
