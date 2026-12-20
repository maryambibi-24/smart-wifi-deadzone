"""Parsing and comparison helpers for before-and-after network snapshots."""

import re


def _numeric_value(result):
    if not isinstance(result, dict):
        return None
    value = result.get("value")
    if value is None:
        return None
    match = re.search(r"-?\d+(?:\.\d+)?", str(value))
    return float(match.group()) if match else None


def build_performance_snapshot(wifi_scan, diagnostics):
    """Convert existing scanner and diagnostic results into stored metrics."""
    diagnostics = diagnostics if isinstance(diagnostics, dict) else {}
    signal_strength = None
    if isinstance(wifi_scan, dict) and wifi_scan.get("success") and wifi_scan.get("connected"):
        signal_strength = _numeric_value({
            "value": wifi_scan.get("signal")
        })

    gateway = diagnostics.get("gateway")
    internet = diagnostics.get("internet")
    dns = diagnostics.get("dns")
    return {
        "signal_strength": signal_strength,
        "average_latency_ms": _numeric_value(diagnostics.get("latency")),
        "packet_loss_percent": _numeric_value(diagnostics.get("packet_loss")),
        "gateway_connected": (
            gateway.get("connected")
            if isinstance(gateway, dict)
            else None
        ),
        "internet_connected": (
            internet.get("status") == "Success"
            if isinstance(internet, dict)
            else None
        ),
        "dns_status": (
            dns.get("status")
            if isinstance(dns, dict)
            else None
        ),
        "details": {
            "wifi_scan": wifi_scan if isinstance(wifi_scan, dict) else {},
            "diagnostics": diagnostics,
        },
    }


def _numeric_comparison(baseline, after, lower_is_better):
    if baseline is None or after is None:
        return {
            "baseline": baseline,
            "after": after,
            "change": None,
            "improvement_percent": None,
            "status": "unavailable",
        }

    change = round(after - baseline, 2)
    if lower_is_better:
        improvement = round(baseline - after, 2)
    else:
        improvement = round(after - baseline, 2)
    improvement_percent = (
        round(improvement / abs(baseline) * 100, 1)
        if baseline != 0
        else None
    )
    status = (
        "improved" if improvement > 0
        else "worsened" if improvement < 0
        else "unchanged"
    )
    return {
        "baseline": baseline,
        "after": after,
        "change": change,
        "improvement_percent": improvement_percent,
        "status": status,
    }


def _status_comparison(baseline, after):
    if baseline is None or after is None:
        status = "unavailable"
    elif baseline == after:
        status = "unchanged"
    elif after in (True, "Success"):
        status = "improved"
    elif baseline in (True, "Success"):
        status = "worsened"
    else:
        status = "changed"
    return {
        "baseline": baseline,
        "after": after,
        "change": None if status == "unchanged" else status,
        "improvement_percent": None,
        "status": status,
    }


def compare_performance_snapshots(baseline, after):
    """Compare measured metrics, normalizing improvement direction."""
    return {
        "signal_strength": _numeric_comparison(
            baseline.get("signal_strength"),
            after.get("signal_strength"),
            lower_is_better=False,
        ),
        "average_latency_ms": _numeric_comparison(
            baseline.get("average_latency_ms"),
            after.get("average_latency_ms"),
            lower_is_better=True,
        ),
        "packet_loss_percent": _numeric_comparison(
            baseline.get("packet_loss_percent"),
            after.get("packet_loss_percent"),
            lower_is_better=True,
        ),
        "gateway_connectivity": _status_comparison(
            baseline.get("gateway_connected"),
            after.get("gateway_connected"),
        ),
        "internet_connectivity": _status_comparison(
            baseline.get("internet_connected"),
            after.get("internet_connected"),
        ),
        "dns_response": _status_comparison(
            baseline.get("dns_status"),
            after.get("dns_status"),
        ),
    }
