"""集群数据包 .clusterpkg 打包与校验。"""
from __future__ import annotations

import hashlib
import io
import json
import subprocess
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import yaml
from sqlalchemy.orm import Session

from app.models.cluster_record import ClusterTaskLog, ClusterTaskRecord
from app.models.user import User
from app.services.cluster_record_service import cluster_record_service
from app.services.data_asset_service import data_asset_service


FORBIDDEN_KEYS = {
    "hashed_password",
    "password",
    "secret_key",
    "SECRET_KEY",
    "access_token",
    "refresh_token",
    "smtp_password",
    "SMTP_PASSWORD",
}


class ClusterPackageService:
    SCHEMA_VERSION = "1.0"
    MAX_RESTORE_LOGS = 5000

    def _git_commit(self) -> Optional[str]:
        try:
            out = subprocess.check_output(
                ["git", "rev-parse", "--short", "HEAD"],
                stderr=subprocess.DEVNULL,
                timeout=2,
            )
            return out.decode("utf-8", errors="ignore").strip() or None
        except Exception:
            return None

    def _sanitize(self, obj: Any) -> Any:
        if isinstance(obj, dict):
            return {
                k: self._sanitize(v)
                for k, v in obj.items()
                if k not in FORBIDDEN_KEYS and "password" not in str(k).lower()
            }
        if isinstance(obj, list):
            return [self._sanitize(x) for x in obj]
        return obj

    def _write_and_hash(self, zf: zipfile.ZipFile, arcname: str, data: bytes, checksums: List[str]) -> None:
        zf.writestr(arcname, data)
        checksums.append(f"{hashlib.sha256(data).hexdigest()}  {arcname}")

    def build_package(
        self,
        db: Session,
        user: User,
        *,
        runtime_task_id: int,
        include_logs: bool = True,
        metrics: Optional[Dict[str, Any]] = None,
        task_snapshot: Optional[Dict[str, Any]] = None,
        paths: Optional[Dict[str, Any]] = None,
        replay_mode: bool = False,
    ) -> Tuple[str, bytes, Dict[str, Any]]:
        record = cluster_record_service.get_by_runtime_task_id(db, runtime_task_id)
        if record is None:
            raise FileNotFoundError("任务记录不存在")

        config = {}
        if record.config_snapshot:
            try:
                config = json.loads(record.config_snapshot)
            except Exception:
                config = {"raw": record.config_snapshot}
        if task_snapshot:
            config = {**config, **task_snapshot}
        config = self._sanitize(config)

        manifest = {
            "package_type": "cluster_mission",
            "schema_version": self.SCHEMA_VERSION,
            "platform_version": "1.0.0",
            "task_id": runtime_task_id,
            "record_id": record.id,
            "preset": record.preset_mission_type,
            "decision_mode": record.decision_mode,
            "algorithm": record.avoidance_path_algorithm,
            "coordinate_frame": config.get("coordinate_frame") or "NEU",
            "reference_origin_lla": config.get("reference_origin_lla")
            or config.get("origin_lla")
            or [120.0, 60.05, 0.0],
            "distance_unit": "m",
            "angle_unit": "deg",
            "random_seed": config.get("random_seed", 0),
            "created_by": user.id,
            "created_at": datetime.utcnow().isoformat() + "Z",
            "git_commit": self._git_commit(),
            "replay_only": bool(replay_mode),
            "has_result": bool(record.result_summary),
        }

        metrics_payload = self._sanitize(
            metrics
            or {
                "decision_mode": record.decision_mode,
                "algorithm": record.avoidance_path_algorithm,
                "state": record.state,
                "phase": record.phase,
            }
        )

        buf = io.BytesIO()
        checksums: List[str] = []
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            self._write_and_hash(
                zf,
                "manifest.json",
                json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"),
                checksums,
            )
            self._write_and_hash(
                zf,
                "mission.yaml",
                yaml.safe_dump(config, allow_unicode=True, sort_keys=False).encode("utf-8"),
                checksums,
            )
            aircraft = config.get("aircraft_configs") or {}
            formations = config.get("formations_plan") or []
            threats = config.get("threat_zones") or []
            routes = {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {"kind": "patrol"},
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [
                                [p.get("lon") or p.get("longitude") or 0, p.get("lat") or p.get("latitude") or 0]
                                for p in (config.get("patrol_waypoints") or [])
                            ],
                        },
                    }
                ],
            }
            self._write_and_hash(
                zf, "aircraft.json", json.dumps(aircraft, ensure_ascii=False, indent=2).encode("utf-8"), checksums
            )
            self._write_and_hash(
                zf, "formations.json", json.dumps(formations, ensure_ascii=False, indent=2).encode("utf-8"), checksums
            )
            self._write_and_hash(
                zf, "threats.geojson", json.dumps({"type": "FeatureCollection", "features": threats}, ensure_ascii=False).encode("utf-8"), checksums
            )
            self._write_and_hash(
                zf, "routes.geojson", json.dumps(routes, ensure_ascii=False, indent=2).encode("utf-8"), checksums
            )
            self._write_and_hash(
                zf,
                "planner.json",
                json.dumps(
                    {
                        "algorithm": record.avoidance_path_algorithm,
                        "decision_mode": record.decision_mode,
                    },
                    ensure_ascii=False,
                    indent=2,
                ).encode("utf-8"),
                checksums,
            )
            self._write_and_hash(
                zf, "metrics.json", json.dumps(metrics_payload, ensure_ascii=False, indent=2).encode("utf-8"), checksums
            )
            result_summary: Any = {}
            if record.result_summary:
                try:
                    result_summary = json.loads(record.result_summary)
                except Exception:
                    result_summary = {"raw": record.result_summary}
            self._write_and_hash(
                zf,
                "result.json",
                json.dumps(self._sanitize(result_summary), ensure_ascii=False, indent=2).encode("utf-8"),
                checksums,
            )
            path_bundle = paths or {}
            self._write_and_hash(
                zf,
                "paths/initial.geojson",
                json.dumps(path_bundle.get("initial") or {"type": "FeatureCollection", "features": []}, ensure_ascii=False).encode("utf-8"),
                checksums,
            )
            self._write_and_hash(
                zf,
                "paths/active.geojson",
                json.dumps(path_bundle.get("active") or {"type": "FeatureCollection", "features": []}, ensure_ascii=False).encode("utf-8"),
                checksums,
            )
            candidates = path_bundle.get("candidates") or []
            cand_lines = "\n".join(json.dumps(c, ensure_ascii=False) for c in candidates)
            self._write_and_hash(zf, "paths/candidates.jsonl", (cand_lines + ("\n" if cand_lines else "")).encode("utf-8"), checksums)

            if include_logs:
                logs = (
                    db.query(ClusterTaskLog)
                    .filter(ClusterTaskLog.runtime_task_id == int(runtime_task_id))
                    .order_by(ClusterTaskLog.id.asc())
                    .all()
                )
                lines = [
                    json.dumps(cluster_record_service.log_to_dict(row), ensure_ascii=False)
                    for row in logs
                ]
                self._write_and_hash(
                    zf, "logs/task.jsonl", ("\n".join(lines) + ("\n" if lines else "")).encode("utf-8"), checksums
                )
                self._write_and_hash(zf, "logs/errors.jsonl", b"", checksums)
                self._write_and_hash(zf, "decisions.jsonl", b"", checksums)

            from app.services.cluster_trajectory_service import cluster_trajectory_service

            telemetry_bytes = cluster_trajectory_service.read_bytes(runtime_task_id)
            if telemetry_bytes:
                self._write_and_hash(zf, "telemetry/tracks.jsonl", telemetry_bytes, checksums)
                summary = cluster_trajectory_service.summary(runtime_task_id)
                self._write_and_hash(
                    zf,
                    "telemetry/summary.json",
                    json.dumps(summary, ensure_ascii=False, indent=2).encode("utf-8"),
                    checksums,
                )
            else:
                self._write_and_hash(
                    zf,
                    "telemetry/README.txt",
                    b"No trajectory samples were recorded for this task.\n",
                    checksums,
                )
            self._write_and_hash(
                zf,
                "replay/README.txt",
                b"Place mission.acmi here for replay packages.\n",
                checksums,
            )
            self._write_and_hash(zf, "checksums.sha256", ("\n".join(checksums) + "\n").encode("utf-8"), checksums)

        filename = f"mission_{runtime_task_id}.clusterpkg"
        return filename, buf.getvalue(), manifest

    def verify_package(self, data: bytes) -> Dict[str, Any]:
        data_asset_service.validate_zip_safety(data)
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = set(zf.namelist())
            required = {"manifest.json", "checksums.sha256", "mission.yaml"}
            missing = sorted(required - names)
            if missing:
                raise ValueError(f"缺少必要文件: {', '.join(missing)}")
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            if str(manifest.get("schema_version") or "") != self.SCHEMA_VERSION:
                # allow forward-compatible minor later; currently strict 1.0
                if not str(manifest.get("schema_version") or "").startswith("1."):
                    raise ValueError(f"不支持的 schema_version: {manifest.get('schema_version')}")
            self._verify_checksums(zf, names)
            return {
                "ok": True,
                "manifest": manifest,
                "entries": sorted(names),
                "replay_only": bool(manifest.get("replay_only")),
            }

    def _verify_checksums(self, zf: zipfile.ZipFile, names: Set[str]) -> None:
        if "checksums.sha256" not in names:
            return
        checks = zf.read("checksums.sha256").decode("utf-8", errors="replace").splitlines()
        for line in checks:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            expected, rel = parts[0], parts[-1].lstrip("*")
            if rel == "checksums.sha256":
                continue
            if rel not in names:
                raise ValueError(f"校验清单引用缺失文件: {rel}")
            actual = hashlib.sha256(zf.read(rel)).hexdigest()
            if actual != expected:
                raise ValueError(f"校验失败: {rel}")

    @staticmethod
    def _parse_iso_datetime(value: Any) -> Optional[datetime]:
        if not value:
            return None
        text = str(value).strip().replace("Z", "+00:00")
        if not text:
            return None
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
        return parsed

    def export_and_register(
        self,
        db: Session,
        user: User,
        *,
        runtime_task_id: int,
        metrics: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        filename, data, manifest = self.build_package(
            db,
            user,
            runtime_task_id=runtime_task_id,
            metrics=metrics,
        )
        asset = data_asset_service.register_bytes_asset(
            db,
            user,
            name=f"task_{runtime_task_id}_full",
            asset_type="cluster_mission_package",
            data=data,
            file_name=filename,
            metadata={**manifest, "export_kind": "full_package", "scope": "task_full"},
            source_type="export",
        )
        return data_asset_service.asset_to_dict(asset)

    def restore_as_task(
        self,
        db: Session,
        user: User,
        *,
        filename: str,
        data: bytes,
    ) -> Dict[str, Any]:
        """把导出/下载的完整数据包还原成一条新的任务记录（配置 + 结果 + 日志 + 轨迹）。

        新任务归属当前用户，runtime_task_id 重新分配，原任务号只作为来源信息记录。
        """
        from app.services.cluster_trajectory_service import cluster_trajectory_service

        data_asset_service.validate_zip_safety(data)

        manifest: Dict[str, Any] = {}
        mission: Dict[str, Any] = {}
        metrics: Dict[str, Any] = {}
        result: Dict[str, Any] = {}
        log_payloads: List[Dict[str, Any]] = []
        tracks_bytes = b""

        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = set(zf.namelist())
            if "manifest.json" not in names:
                raise ValueError("缺少 manifest.json，不是合法的任务数据包")
            manifest = json.loads(zf.read("manifest.json").decode("utf-8")) or {}
            self._verify_checksums(zf, names)

            if "mission.yaml" in names:
                try:
                    loaded = yaml.safe_load(zf.read("mission.yaml").decode("utf-8", errors="replace"))
                except Exception:
                    loaded = None
                if isinstance(loaded, dict):
                    mission = loaded

            for arcname, target in (("metrics.json", metrics), ("result.json", result)):
                if arcname not in names:
                    continue
                try:
                    loaded = json.loads(zf.read(arcname).decode("utf-8"))
                except Exception:
                    continue
                if isinstance(loaded, dict):
                    target.update(loaded)

            if "logs/task.jsonl" in names:
                for line in zf.read("logs/task.jsonl").decode("utf-8", errors="replace").splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(row, dict):
                        log_payloads.append(row)
                        if len(log_payloads) >= self.MAX_RESTORE_LOGS:
                            break

            if "telemetry/tracks.jsonl" in names:
                tracks_bytes = zf.read("telemetry/tracks.jsonl")

        mission = self._sanitize(mission)
        mission["imported_from_package"] = {
            "source_task_id": manifest.get("task_id"),
            "source_record_id": manifest.get("record_id"),
            "package_type": manifest.get("package_type"),
            "schema_version": manifest.get("schema_version"),
            "git_commit": manifest.get("git_commit"),
            "package_created_at": manifest.get("created_at"),
            "source_filename": filename,
            "imported_at": datetime.utcnow().isoformat() + "Z",
            "imported_by": user.id,
        }

        new_task_id = cluster_record_service.max_runtime_task_id(db) + 1
        record = cluster_record_service.create_record(
            db,
            runtime_task_id=new_task_id,
            owner_id=user.id,
            mission_id=manifest.get("mission_id") or mission.get("mission_id") or f"imported-{new_task_id}",
            preset_mission_type=manifest.get("preset") or mission.get("preset_mission_type"),
            decision_mode=manifest.get("decision_mode") or mission.get("decision_mode"),
            avoidance_path_algorithm=manifest.get("algorithm") or mission.get("avoidance_path_algorithm"),
            strike_tracking_algorithm=mission.get("strike_tracking_algorithm"),
            execution_mode=mission.get("execution_mode"),
            state=str(metrics.get("state") or "completed"),
            phase=metrics.get("phase"),
            config_snapshot=mission,
        )

        if result:
            cluster_record_service.update_state(db, new_task_id, result_summary=result)

        log_rows = [
            ClusterTaskLog(
                task_record_id=record.id,
                runtime_task_id=new_task_id,
                timestamp=self._parse_iso_datetime(row.get("timestamp")) or datetime.utcnow(),
                phase=row.get("phase"),
                action=row.get("action"),
                status=row.get("status"),
                message=row.get("message"),
                reason=row.get("reason"),
                correlation_id=row.get("correlation_id"),
                payload=json.dumps(row.get("payload"), ensure_ascii=False, default=str)
                if row.get("payload") is not None
                else None,
            )
            for row in log_payloads
        ]
        if log_rows:
            db.add_all(log_rows)
            db.commit()

        if tracks_bytes:
            cluster_trajectory_service.path_for(new_task_id).write_bytes(tracks_bytes)

        db.refresh(record)
        detail = cluster_record_service.record_to_dict(record)
        detail["restored_log_count"] = len(log_rows)
        detail["restored_telemetry"] = bool(tracks_bytes)
        return detail


cluster_package_service = ClusterPackageService()
