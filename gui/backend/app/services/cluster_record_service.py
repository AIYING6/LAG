"""集群任务记录与日志持久化。"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.cluster_record import ClusterTaskLog, ClusterTaskRecord


def _parse_json(raw: Optional[str]) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except Exception:
        return raw


class ClusterRecordService:
    def get_by_runtime_task_id(self, db: Session, runtime_task_id: int) -> Optional[ClusterTaskRecord]:
        return (
            db.query(ClusterTaskRecord)
            .filter(ClusterTaskRecord.runtime_task_id == int(runtime_task_id))
            .first()
        )

    def max_runtime_task_id(self, db: Session) -> int:
        value = db.query(func.max(ClusterTaskRecord.runtime_task_id)).scalar()
        return int(value or 0)

    def list_by_owner(
        self,
        db: Session,
        owner_id: int,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> List[ClusterTaskRecord]:
        q = (
            db.query(ClusterTaskRecord)
            .filter(ClusterTaskRecord.owner_id == int(owner_id))
            .order_by(
                ClusterTaskRecord.updated_at.desc(),
                ClusterTaskRecord.id.desc(),
            )
        )
        if offset:
            q = q.offset(offset)
        if limit and limit > 0:
            q = q.limit(min(int(limit), 500))
        return q.all()

    def create_record(
        self,
        db: Session,
        *,
        runtime_task_id: int,
        owner_id: int,
        mission_id: Optional[str] = None,
        preset_mission_type: Optional[str] = None,
        decision_mode: Optional[str] = None,
        avoidance_path_algorithm: Optional[str] = None,
        strike_tracking_algorithm: Optional[str] = None,
        execution_mode: Optional[str] = None,
        state: Optional[str] = None,
        phase: Optional[str] = None,
        config_snapshot: Any = None,
    ) -> ClusterTaskRecord:
        existing = self.get_by_runtime_task_id(db, runtime_task_id)
        if existing is not None:
            existing.owner_id = owner_id
            existing.mission_id = mission_id
            existing.preset_mission_type = preset_mission_type
            existing.decision_mode = decision_mode
            existing.avoidance_path_algorithm = avoidance_path_algorithm
            existing.strike_tracking_algorithm = strike_tracking_algorithm
            existing.execution_mode = execution_mode
            existing.state = state
            existing.phase = phase
            if config_snapshot is not None:
                existing.config_snapshot = json.dumps(config_snapshot, ensure_ascii=False, default=str)
            existing.updated_at = datetime.utcnow()
            db.commit()
            db.refresh(existing)
            return existing

        row = ClusterTaskRecord(
            runtime_task_id=int(runtime_task_id),
            owner_id=int(owner_id),
            mission_id=mission_id,
            preset_mission_type=preset_mission_type,
            decision_mode=decision_mode,
            avoidance_path_algorithm=avoidance_path_algorithm,
            strike_tracking_algorithm=strike_tracking_algorithm,
            execution_mode=execution_mode,
            state=state,
            phase=phase,
            config_snapshot=json.dumps(config_snapshot, ensure_ascii=False, default=str)
            if config_snapshot is not None
            else None,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return row

    def update_state(
        self,
        db: Session,
        runtime_task_id: int,
        *,
        state: Optional[str] = None,
        phase: Optional[str] = None,
        result_summary: Any = None,
        completed: bool = False,
    ) -> Optional[ClusterTaskRecord]:
        row = self.get_by_runtime_task_id(db, runtime_task_id)
        if row is None:
            return None
        if state is not None:
            row.state = state
        if phase is not None:
            row.phase = phase
        if result_summary is not None:
            row.result_summary = json.dumps(result_summary, ensure_ascii=False, default=str)
        if completed:
            row.completed_at = datetime.utcnow()
        row.updated_at = datetime.utcnow()
        db.commit()
        db.refresh(row)
        return row

    def merge_config_snapshot(
        self,
        db: Session,
        runtime_task_id: int,
        patch: Dict[str, Any],
    ) -> Optional[ClusterTaskRecord]:
        row = self.get_by_runtime_task_id(db, runtime_task_id)
        if row is None:
            return None
        current = _parse_json(row.config_snapshot)
        if not isinstance(current, dict):
            current = {}
        current.update(patch or {})
        row.config_snapshot = json.dumps(current, ensure_ascii=False, default=str)
        row.updated_at = datetime.utcnow()
        db.commit()
        db.refresh(row)
        return row

    def append_log(
        self,
        db: Session,
        *,
        runtime_task_id: int,
        phase: Optional[str] = None,
        action: Optional[str] = None,
        status: Optional[str] = None,
        message: Optional[str] = None,
        reason: Optional[str] = None,
        correlation_id: Optional[str] = None,
        payload: Any = None,
        timestamp: Optional[datetime] = None,
    ) -> Optional[ClusterTaskLog]:
        record = self.get_by_runtime_task_id(db, runtime_task_id)
        if record is None:
            return None
        row = ClusterTaskLog(
            task_record_id=record.id,
            runtime_task_id=int(runtime_task_id),
            timestamp=timestamp or datetime.utcnow(),
            phase=phase,
            action=action,
            status=status,
            message=message,
            reason=reason,
            correlation_id=correlation_id,
            payload=json.dumps(payload, ensure_ascii=False, default=str) if payload is not None else None,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return row

    def list_logs(
        self,
        db: Session,
        runtime_task_id: int,
        *,
        limit: int = 200,
        offset: int = 0,
    ) -> List[ClusterTaskLog]:
        q = (
            db.query(ClusterTaskLog)
            .filter(ClusterTaskLog.runtime_task_id == int(runtime_task_id))
            .order_by(ClusterTaskLog.id.asc())
        )
        if offset:
            q = q.offset(offset)
        if limit and limit > 0:
            q = q.limit(limit)
        return q.all()

    @staticmethod
    def _aircraft_coord_from_config(aircraft_id: str, cfg: Dict[str, Any]) -> Dict[str, Any]:
        """Normalize aircraft_configs entry into flat lat/lon/alt/coalition for Me Data UI."""
        position = cfg.get("position") if isinstance(cfg.get("position"), dict) else {}
        init_state = cfg.get("init_state") if isinstance(cfg.get("init_state"), dict) else {}

        def _pick_float(*values: Any) -> Optional[float]:
            for value in values:
                if value is None or value == "":
                    continue
                try:
                    number = float(value)
                except (TypeError, ValueError):
                    continue
                if number == number:  # not NaN
                    return number
            return None

        lat = _pick_float(
            cfg.get("lat"),
            position.get("lat"),
            position.get("latitude"),
            init_state.get("ic_lat_geod_deg"),
        )
        lon = _pick_float(
            cfg.get("lon"),
            position.get("lon"),
            position.get("longitude"),
            init_state.get("ic_long_gc_deg"),
        )
        alt = _pick_float(
            cfg.get("alt"),
            position.get("alt"),
            position.get("altitude"),
        )
        if alt is None:
            alt_ft = _pick_float(init_state.get("ic_h_sl_ft"))
            if alt_ft is not None:
                alt = alt_ft * 0.3048

        color = str(cfg.get("coalition") or cfg.get("color") or cfg.get("team") or "").strip().lower()
        if color in {"red", "r"}:
            coalition = "red"
        elif color in {"blue", "b"}:
            coalition = "blue"
        else:
            uid = str(aircraft_id or "").upper()
            if uid.startswith("A"):
                coalition = "red"
            elif uid.startswith("B"):
                coalition = "blue"
            else:
                coalition = None

        return {
            "id": aircraft_id,
            "model": cfg.get("model") or cfg.get("aircraft_type"),
            "lat": lat,
            "lon": lon,
            "alt": alt,
            "coalition": coalition,
        }

    def record_to_dict(self, row: ClusterTaskRecord, *, include_snapshot: bool = True) -> Dict[str, Any]:
        snapshot = _parse_json(row.config_snapshot)
        result_summary = _parse_json(row.result_summary) if include_snapshot else None
        formation_store = []
        aircraft_coords: List[Dict[str, Any]] = []
        if isinstance(snapshot, dict):
            raw_store = snapshot.get("formation_store") or []
            if isinstance(raw_store, list):
                formation_store = raw_store
            if not formation_store:
                plan = snapshot.get("formations_plan") or []
                if isinstance(plan, list):
                    formation_store = plan
            imported = snapshot.get("imported_coordinates")
            if isinstance(imported, list) and imported:
                for item in imported:
                    if not isinstance(item, dict):
                        continue
                    acid = str(item.get("id") or item.get("uid") or "").strip()
                    if not acid:
                        continue
                    # Prefer explicit import fields, then fall back to nested init_state/color.
                    merged = dict(item)
                    if "init_state" not in merged and any(
                        key in item for key in ("ic_lat_geod_deg", "ic_long_gc_deg", "ic_h_sl_ft")
                    ):
                        merged["init_state"] = {
                            "ic_lat_geod_deg": item.get("ic_lat_geod_deg"),
                            "ic_long_gc_deg": item.get("ic_long_gc_deg"),
                            "ic_h_sl_ft": item.get("ic_h_sl_ft"),
                        }
                    aircraft_coords.append(self._aircraft_coord_from_config(acid, merged))
            else:
                configs = snapshot.get("aircraft_configs") or {}
                if isinstance(configs, dict):
                    for acid, cfg in configs.items():
                        if not isinstance(cfg, dict):
                            continue
                        aircraft_coords.append(self._aircraft_coord_from_config(acid, cfg))
        return {
            "id": row.id,
            "runtime_task_id": row.runtime_task_id,
            "mission_id": row.mission_id,
            "owner_id": row.owner_id,
            "preset_mission_type": row.preset_mission_type,
            "decision_mode": row.decision_mode,
            "avoidance_path_algorithm": row.avoidance_path_algorithm,
            "strike_tracking_algorithm": row.strike_tracking_algorithm,
            "execution_mode": row.execution_mode,
            "state": row.state,
            "phase": row.phase,
            "formation_count": len(formation_store) if isinstance(formation_store, list) else 0,
            "aircraft_count": len(aircraft_coords),
            "formation_store": formation_store if include_snapshot else None,
            "aircraft_coordinates": aircraft_coords if include_snapshot else None,
            "config_snapshot": snapshot if include_snapshot else None,
            "result_summary": result_summary,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
            "completed_at": row.completed_at.isoformat() if row.completed_at else None,
        }

    def log_to_dict(self, row: ClusterTaskLog) -> Dict[str, Any]:
        payload = _parse_json(row.payload)
        return {
            "id": row.id,
            "task_id": row.runtime_task_id,
            "timestamp": row.timestamp.isoformat() if row.timestamp else None,
            "phase": row.phase,
            "action": row.action,
            "status": row.status,
            "message": row.message,
            "reason": row.reason,
            "correlation_id": row.correlation_id,
            "payload": payload,
        }


cluster_record_service = ClusterRecordService()
