async function scanWifi() {
    const button = document.getElementById("scanBtn");
    const message = document.getElementById("scanMessage");
    button.disabled = true;
    button.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Scanning...';
    message.textContent = "Retrieving Wi-Fi information...";

    try {
        const response = await fetch("/api/wifi/scan");
        const data = await response.json();
        if (!response.ok || !data.success) {
            message.textContent = data.message || "Wi-Fi scan failed.";
            document.getElementById("connectionStatus").textContent = "Scan Failed";
            return;
        }
        if (!data.connected) {
            document.getElementById("connectionStatus").textContent = "Disconnected";
            document.getElementById("ssid").textContent = "No Active Connection";
            message.textContent = data.message;
            return;
        }

        document.getElementById("ssid").textContent = data.ssid;
        document.getElementById("interfaceName").textContent = data.interface;
        document.getElementById("interface").textContent = data.interface;
        document.getElementById("bssid").textContent = data.bssid;
        document.getElementById("signal").textContent = data.signal;

        const percentage = parseInt(data.signal, 10);
        const signalBar = document.getElementById("signalBar");
        signalBar.style.width = Number.isNaN(percentage)
            ? "0%" : Math.min(100, Math.max(0, percentage)) + "%";

        document.getElementById("channel").textContent = data.channel;
        document.getElementById("frequency").textContent = data.frequency;
        document.getElementById("radioType").textContent = data.radio_type;
        document.getElementById("receiveRate").textContent =
            data.receive_rate + " Mbps";
        document.getElementById("transmitRate").textContent =
            data.transmit_rate + " Mbps";
        document.getElementById("connectionStatus").textContent = "Connected";
        message.textContent = "Wi-Fi information retrieved successfully.";
        document.getElementById("lastScan").textContent =
            new Date().toLocaleString();
    } catch (error) {
        message.textContent = "Unable to communicate with the Flask server.";
        console.error("Wi-Fi scan failed:", error);
    } finally {
        button.disabled = false;
        button.innerHTML =
            '<i class="fa-solid fa-rotate"></i> Scan Connected Wi-Fi';
    }
}
