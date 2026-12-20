CHANNEL_CANDIDATES = {
    "2.4 GHz": tuple(range(1, 14)),
    "5 GHz": (36, 40, 44, 48, 52, 56, 60, 64, 100, 104, 108, 112,
              116, 120, 124, 128, 132, 136, 140, 144, 149, 153, 157,
              161, 165),
    "6 GHz": tuple(5 + 16 * index for index in range(15)),
}

BAND_ORDER = ("2.4 GHz", "5 GHz", "6 GHz", "Unknown")


def _channel_frequency(channel, band):
    if band == "2.4 GHz":
        return 2484 if channel == 14 else 2407 + channel * 5
    if band == "5 GHz":
        return 5000 + channel * 5
    if band == "6 GHz":
        return 5950 + channel * 5
    return None


def _overlap_weight(band, channel, other_channel):
    if band != "2.4 GHz":
        return 1.0 if channel == other_channel else 0.0
    frequency_gap = abs(
        _channel_frequency(channel, band)
        - _channel_frequency(other_channel, band)
    )
    return max(0.0, 1.0 - frequency_gap / 22.0)


def _congestion_level(score):
    if score >= 60:
        return "High"
    if score >= 30:
        return "Moderate"
    return "Low"


def _normalize_network(network):
    if not isinstance(network, dict):
        return None
    try:
        channel = int(network["channel"])
    except (KeyError, TypeError, ValueError):
        channel = None
    if channel is not None and channel <= 0:
        return None
    band = network.get("band", "Unknown")
    if band not in BAND_ORDER:
        band = "Unknown"
    signal = network.get("signal_strength")
    try:
        signal = int(signal) if signal is not None else None
    except (TypeError, ValueError):
        signal = None
    if signal is not None and not 0 <= signal <= 100:
        signal = None
    return {
        "ssid": str(network.get("ssid", "")),
        "bssid": str(network.get("bssid", "")),
        "signal_strength": signal,
        "channel": channel,
        "band": band,
        "frequency_mhz": network.get("frequency_mhz") or (
            _channel_frequency(channel, band) if channel is not None else None
        ),
    }


def analyze_channels(networks, current_network=None):
    normalized = [
        item
        for item in (_normalize_network(network) for network in networks)
        if item is not None
    ]
    current = None
    if isinstance(current_network, dict):
        try:
            current_channel = int(current_network["channel"])
        except (KeyError, TypeError, ValueError):
            current_channel = None
        if current_channel:
            current = {
                "ssid": str(current_network.get("ssid", "")),
                "bssid": str(current_network.get("bssid", "")),
                "channel": current_channel,
                "band": current_network.get("band", "Unknown"),
            }

    current_bssid = current["bssid"].casefold() if current else ""
    for network in normalized:
        network["is_current"] = (
            bool(current_bssid)
            and network["bssid"].casefold() == current_bssid
        )

    scored_networks = [
        network for network in normalized if network["channel"] is not None
    ]
    bands = sorted(
        {network["band"] for network in scored_networks},
        key=BAND_ORDER.index,
    )
    channel_distribution = []
    recommendations = []
    for band in bands:
        observed_channels = {
            network["channel"]
            for network in scored_networks
            if network["band"] == band
        }
        channels = sorted(
            set(CHANNEL_CANDIDATES.get(band, ())) | observed_channels
        )
        band_networks = [
            network for network in scored_networks if network["band"] == band
        ]
        for channel in channels:
            neighbors = [
                (
                    network,
                    _overlap_weight(band, channel, network["channel"]),
                )
                for network in band_networks
            ]
            neighbors = [
                (network, overlap)
                for network, overlap in neighbors
                if overlap > 0
            ]
            impact = sum(
                overlap * max(
                    0.25,
                    (
                        0.5
                        if network["signal_strength"] is None
                        else network["signal_strength"] / 100.0
                    ),
                )
                for network, overlap in neighbors
            )
            score = min(100, round(impact * 20))
            channel_distribution.append({
                "band": band,
                "channel": channel,
                "network_count": sum(
                    network["channel"] == channel for network in band_networks
                ),
                "overlapping_network_count": len(neighbors),
                "congestion_score": score,
                "congestion_level": _congestion_level(score),
            })

        candidates = [
            entry for entry in channel_distribution
            if entry["band"] == band
            and entry["channel"] in CHANNEL_CANDIDATES.get(band, ())
            and not (
                current
                and current["band"] == band
                and current["channel"] == entry["channel"]
            )
        ]
        candidates.sort(
            key=lambda entry: (entry["congestion_score"], entry["channel"])
        )
        for entry in candidates[:3]:
            recommendations.append({
                "band": band,
                "channel": entry["channel"],
                "congestion_score": entry["congestion_score"],
                "congestion_level": entry["congestion_level"],
            })

    normalized.sort(key=lambda network: (
        BAND_ORDER.index(network["band"]),
        network["channel"] or 0,
        -(network["signal_strength"] or 0),
        network["bssid"].casefold(),
    ))
    return {
        "network_count": len(normalized),
        "bands": bands,
        "networks": normalized,
        "channel_distribution": channel_distribution,
        "recommendations": recommendations,
        "current_network": current,
        "method_note": (
            "Congestion is an estimate based on visible access points and signal "
            "strength. 2.4 GHz scores include approximate 22 MHz channel overlap; "
            "5/6 GHz scores count same-channel networks because channel width and "
            "airtime are not reported by the Windows scan."
        ),
        "recommendation_note": (
            "Recommendations are channels to test, not automatic router changes. "
            "Router support and legal channel availability vary by region."
        ),
    }
