"""
集群机间通信探测融合：汇总各蓝机本地传感器航迹，形成共享态势。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set


def merge_local_tracks_into_pool(
    pool: Dict[str, Dict[str, Any]],
    *,
    source_uid: str,
    tracks: List[Any],
    current_step: int,
) -> None:
    for track in tracks:
        target_id = str(getattr(track, "uid", None) or id(track))
        if target_id in pool:
            existing = pool[target_id]
            if existing.get("source_uid") != source_uid:
                sources = set(existing.get("source_uids") or [existing.get("source_uid")])
                sources.add(source_uid)
                existing["source_uids"] = sorted(sources)
                existing["fused"] = len(sources) > 1
            existing["last_step"] = current_step
            continue
        try:
            if hasattr(track, "get_geodetic"):
                lon, lat, alt = track.get_geodetic()
            else:
                lat = lon = alt = 0.0
        except Exception:
            lat = lon = alt = 0.0
        pool[target_id] = {
            "target_id": target_id,
            "source_uid": source_uid,
            "source_uids": [source_uid],
            "fused": False,
            "last_step": current_step,
            "position": {"lat": float(lat), "lon": float(lon), "alt": float(alt)},
            "track_ref": track,
        }


def prune_stale_tracks(pool: Dict[str, Dict[str, Any]], current_step: int, max_age_steps: int = 90) -> None:
    stale = [
        tid for tid, item in pool.items()
        if current_step - int(item.get("last_step", 0)) > max_age_steps
    ]
    for tid in stale:
        pool.pop(tid, None)


def pool_to_target_ids(pool: Dict[str, Dict[str, Any]]) -> List[str]:
    return list(pool.keys())


def pool_fusion_summary(pool: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    fused = sum(1 for item in pool.values() if item.get("fused"))
    return {
        "shared_track_count": len(pool),
        "fused_track_count": fused,
        "source_count": len({uid for item in pool.values() for uid in (item.get("source_uids") or [])}),
    }


__all__ = [
    "merge_local_tracks_into_pool",
    "prune_stale_tracks",
    "pool_to_target_ids",
    "pool_fusion_summary",
]
