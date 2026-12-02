"""系统运行日志管理（文件白名单）。"""
from __future__ import annotations

import hashlib
import io
import re
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.system_data import SystemLogSetting


class SystemLogService:
    MAX_READ_BYTES = 2 * 1024 * 1024
    MAX_EXPORT_FILES = 50

    def logs_dir(self) -> Path:
        path = Path(settings.LOGS_DIR).resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _safe_resolve(self, file_id: str) -> Path:
        """file_id 仅允许相对文件名，禁止路径穿越。"""
        name = Path(str(file_id or "")).name
        if not name or name in {".", ".."}:
            raise ValueError("非法日志文件标识")
        if not re.fullmatch(r"[\w.\-]+\.(log|zip|txt|jsonl)", name, flags=re.I):
            raise ValueError("不允许的日志文件类型")
        root = self.logs_dir()
        target = (root / name).resolve()
        if root not in target.parents and target != root:
            raise ValueError("禁止访问日志目录之外的路径")
        if not target.exists() or not target.is_file():
            raise FileNotFoundError("日志文件不存在")
        return target

    def list_files(self) -> List[Dict[str, Any]]:
        root = self.logs_dir()
        items: List[Dict[str, Any]] = []
        for path in sorted(root.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            if not path.is_file():
                continue
            if path.suffix.lower() not in {".log", ".zip", ".txt", ".jsonl"}:
                continue
            stat = path.stat()
            items.append(
                {
                    "file_id": path.name,
                    "name": path.name,
                    "size": stat.st_size,
                    "modified_at": datetime.utcfromtimestamp(stat.st_mtime).isoformat() + "Z",
                    "archived": path.suffix.lower() == ".zip",
                    "checksum_sha256": self.sha256_file(path) if stat.st_size <= 20 * 1024 * 1024 else None,
                }
            )
        return items

    def sha256_file(self, path: Path) -> str:
        h = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()

    def read_file(
        self,
        file_id: str,
        *,
        keyword: Optional[str] = None,
        level: Optional[str] = None,
        limit: int = 200,
        offset: int = 0,
    ) -> Dict[str, Any]:
        path = self._safe_resolve(file_id)
        if path.suffix.lower() == ".zip":
            return {
                "file_id": path.name,
                "lines": [],
                "total": 0,
                "message": "压缩归档请下载后查看",
            }
        text = path.read_text(encoding="utf-8", errors="replace")
        if len(text.encode("utf-8", errors="ignore")) > self.MAX_READ_BYTES:
            # 只读尾部，避免大文件拖垮内存
            text = text[-self.MAX_READ_BYTES :]
        lines = text.splitlines()
        filtered: List[str] = []
        level_u = (level or "").upper().strip()
        kw = (keyword or "").strip()
        for line in lines:
            if level_u and level_u not in line.upper():
                continue
            if kw and kw.lower() not in line.lower():
                continue
            filtered.append(line)
        total = len(filtered)
        page = filtered[offset : offset + max(1, min(limit, 1000))]
        return {
            "file_id": path.name,
            "lines": page,
            "total": total,
            "offset": offset,
            "limit": limit,
            "checksum_sha256": self.sha256_file(path),
            "size": path.stat().st_size,
        }

    def download_bytes(self, file_id: str) -> Tuple[str, bytes, str]:
        path = self._safe_resolve(file_id)
        data = path.read_bytes()
        media = "application/zip" if path.suffix.lower() == ".zip" else "text/plain; charset=utf-8"
        return path.name, data, media

    def export_zip(self, file_ids: Optional[List[str]] = None) -> Tuple[str, bytes]:
        files = self.list_files()
        selected = files
        if file_ids:
            allow = {Path(x).name for x in file_ids}
            selected = [f for f in files if f["file_id"] in allow]
        selected = selected[: self.MAX_EXPORT_FILES]
        buf = io.BytesIO()
        checksums: List[str] = []
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for item in selected:
                path = self._safe_resolve(item["file_id"])
                data = path.read_bytes()
                digest = hashlib.sha256(data).hexdigest()
                checksums.append(f"{digest}  {path.name}")
                zf.writestr(path.name, data)
            manifest = {
                "package_type": "system_log_export",
                "schema_version": "1.0",
                "created_at": datetime.utcnow().isoformat() + "Z",
                "files": [i["file_id"] for i in selected],
            }
            import json

            zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            zf.writestr("checksums.sha256", "\n".join(checksums) + "\n")
        name = f"logs_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.zip"
        return name, buf.getvalue()

    def archive_old(self, retention_days: Optional[int] = None) -> Dict[str, Any]:
        days = retention_days if retention_days is not None else self.get_settings_dict()["retention_days"]
        cutoff = datetime.utcnow() - timedelta(days=max(1, int(days)))
        archived = []
        root = self.logs_dir()
        for path in list(root.glob("*.log")):
            mtime = datetime.utcfromtimestamp(path.stat().st_mtime)
            if mtime >= cutoff:
                continue
            zip_path = path.with_suffix(path.suffix + ".zip")
            if zip_path.exists():
                continue
            with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.write(path, arcname=path.name)
            path.unlink(missing_ok=True)
            archived.append(zip_path.name)
        return {"archived": archived, "retention_days": days}

    def delete_file(self, file_id: str) -> None:
        path = self._safe_resolve(file_id)
        path.unlink()

    def get_or_create_settings(self, db: Session) -> SystemLogSetting:
        row = db.query(SystemLogSetting).first()
        if row is None:
            row = SystemLogSetting(retention_days=30, archive_enabled=1)
            db.add(row)
            db.commit()
            db.refresh(row)
        return row

    def get_settings_dict(self, db: Optional[Session] = None) -> Dict[str, Any]:
        if db is None:
            return {"retention_days": 30, "archive_enabled": True}
        row = self.get_or_create_settings(db)
        return {
            "retention_days": int(row.retention_days or 30),
            "archive_enabled": bool(row.archive_enabled),
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
            "updated_by": row.updated_by,
        }

    def update_settings(
        self,
        db: Session,
        *,
        retention_days: int,
        archive_enabled: bool,
        updated_by: Optional[int] = None,
    ) -> Dict[str, Any]:
        row = self.get_or_create_settings(db)
        row.retention_days = max(1, min(int(retention_days), 3650))
        row.archive_enabled = 1 if archive_enabled else 0
        row.updated_by = updated_by
        row.updated_at = datetime.utcnow()
        db.commit()
        return self.get_settings_dict(db)


system_log_service = SystemLogService()
