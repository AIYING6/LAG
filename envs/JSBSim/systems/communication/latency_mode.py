"""Resolve communication latency mode from combat config."""

from typing import Tuple


def resolve_latency_settings(combat) -> Tuple[str, float]:
    """Return (latency_mode, base_latency_ms)."""
    mode = str(getattr(combat, "comm_latency_mode", "low") or "low").lower()
    datalink_type = str(getattr(combat, "comm_datalink_type", "") or "").lower()

    if datalink_type in ("basic", "enhanced", "stealth", "tactical", "advanced", "standard"):
        aliases = {
            "basic": ("high", "comm_high_latency_ms", 500.0),
            "standard": ("low", "comm_low_latency_ms", 50.0),
            "enhanced": ("low", "comm_low_latency_ms", 50.0),
            "advanced": ("low", "comm_low_latency_ms", 50.0),
            "stealth": ("low", "comm_low_latency_ms", 50.0),
            "tactical": ("low", "comm_low_latency_ms", 50.0),
        }
        mode_name, field, default_ms = aliases.get(datalink_type, ("low", "comm_low_latency_ms", 50.0))
        latency_ms = float(getattr(combat, field, default_ms))
        if field == "comm_high_latency_ms" or mode_name == "high":
            latency_ms = float(getattr(combat, "comm_high_latency_ms", latency_ms))
        else:
            latency_ms = float(getattr(combat, "comm_low_latency_ms", latency_ms))
        return mode_name, latency_ms

    if mode == "high":
        return "high", float(getattr(combat, "comm_high_latency_ms", 500.0))

    low_ms = getattr(combat, "comm_low_latency_ms", None)
    if low_ms is not None:
        return "low", float(low_ms)
    return "low", float(getattr(combat, "comm_latency_ms", 50.0))
