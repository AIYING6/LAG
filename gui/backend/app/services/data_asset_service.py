"""数据资产登记、导入预检与导出任务。"""
from __future__ import annotations

import hashlib
import io
import json
import shutil
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.system_data import DataAsset, DataJob
from app.models.user import User
from app.services.permission_service import permission_service


class DataAssetService:
    MAX_UPLOAD_BYTES = 100 * 1024 * 1024
    MAX_ZIP_ENTRIES = 5000
    MAX_UNCOMPRESSED_BYTES = 500 * 1024 * 1024

    def storage_root(self) -> Path:
        root = Path(settings.WEB_ROOT) / "data_assets"
        root.mkdir(parents=True, exist_ok=True)
        return root

    def temp_root(self) -> Path:
        root = self.storage_root() / "_tmp"
        root.mkdir(parents=True, exist_ok=True)
        return root

    def sha256_bytes(self, data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    def sha256_file(self, path: Path) -> str:
        h = hashlib.sha256()
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()

    def list_assets(
        self,
        db: Session,
        user: User,
        *,
        asset_type: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> List[DataAsset]:
        q = db.query(DataAsset)
        if not permission_service.is_admin(user):
            scope = permission_service.resolve_scope(db, user, "system.data.read")
            if scope == "own":
                q = q.filter(DataAsset.owner_id == user.id)
            elif scope == "assigned":
                from app.models.permission import ResourceAssignment

                assigned_ids = [
                    r.resource_id
                    for r in db.query(ResourceAssignment)
                    .filter(
                        ResourceAssignment.resource_type == "data_asset",
                        ResourceAssignment.assigned_user_id == user.id,
                    )
                    .all()
                ]
                q = q.filter(DataAsset.id.in_(assigned_ids or [-1]))
            elif scope != "all":
                return []
        if asset_type:
            q = q.filter(DataAsset.asset_type == asset_type)
        return q.order_by(DataAsset.id.desc()).offset(offset).limit(min(limit, 500)).all()

    def get_asset(self, db: Session, asset_id: int) -> Optional[DataAsset]:
        return db.query(DataAsset).filter(DataAsset.id == int(asset_id)).first()

    def asset_to_dict(self, row: DataAsset) -> Dict[str, Any]:
        return {
            "id": row.id,
            "name": row.name,
            "asset_type": row.asset_type,
            "owner_id": row.owner_id,
            "source_type": row.source_type,
            "schema_version": row.schema_version,
            "version": row.version,
            "file_name": row.file_name,
            "file_size": row.file_size,
            "content_type": row.content_type,
            "checksum_sha256": row.checksum_sha256,
            "metadata": json.loads(row.metadata_json) if row.metadata_json else None,
            "status": row.status,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        }

    def validate_zip_safety(self, data: bytes) -> None:
        if len(data) > self.MAX_UPLOAD_BYTES:
            raise ValueError("上传文件超过大小限制")
        # ZIP magic
        if not (data.startswith(b"PK\x03\x04") or data.startswith(b"PK\x05\x06")):
            raise ValueError("文件不是合法 ZIP（魔数校验失败）")
        bio = io.BytesIO(data)
        with zipfile.ZipFile(bio) as zf:
            infos = zf.infolist()
            if len(infos) > self.MAX_ZIP_ENTRIES:
                raise ValueError("ZIP 条目过多，疑似压缩炸弹")
            total_uncomp = 0
            for info in infos:
                name = info.filename.replace("\\", "/")
                if name.startswith("/") or ".." in name.split("/"):
                    raise ValueError(f"非法 ZIP 路径: {info.filename}")
                total_uncomp += max(0, int(info.file_size))
                if total_uncomp > self.MAX_UNCOMPRESSED_BYTES:
                    raise ValueError("解压后体积超限，疑似压缩炸弹")
                if info.file_size > 0 and info.compress_size > 0:
                    ratio = info.file_size / max(1, info.compress_size)
                    if ratio > 100 and info.file_size > 10 * 1024 * 1024:
                        raise ValueError("压缩比异常，疑似压缩炸弹")

    def validate_import(
        self,
        db: Session,
        user: User,
        *,
        filename: str,
        data: bytes,
    ) -> Dict[str, Any]:
        self.validate_zip_safety(data)
        digest = self.sha256_bytes(data)
        tmp_name = f"import_{user.id}_{datetime.utcnow().strftime('%Y%m%d%H%M%S')}_{digest[:8]}.bin"
        tmp_path = self.temp_root() / tmp_name
        tmp_path.write_bytes(data)

        manifest: Dict[str, Any] = {}
        preview: Dict[str, Any] = {"entries": []}
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = zf.namelist()
            preview["entries"] = names[:100]
            if "manifest.json" in names:
                manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            if "checksums.sha256" in names:
                checks = zf.read("checksums.sha256").decode("utf-8", errors="replace").splitlines()
                for line in checks:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    parts = line.split()
                    if len(parts) < 2:
                        continue
                    expected, rel = parts[0], parts[-1].lstrip("*")
                    if rel not in names:
                        raise ValueError(f"校验清单引用缺失文件: {rel}")
                    actual = hashlib.sha256(zf.read(rel)).hexdigest()
                    if actual != expected:
                        raise ValueError(f"校验失败: {rel}")

        schema_version = str(manifest.get("schema_version") or "1.0")
        package_type = str(manifest.get("package_type") or "unknown")
        job = DataJob(
            job_type="import",
            requested_by=user.id,
            asset_type=package_type,
            status="validated",
            progress=0.3,
            options_json=json.dumps(
                {
                    "tmp_path": str(tmp_path),
                    "filename": filename,
                    "checksum_sha256": digest,
                    "manifest": manifest,
                },
                ensure_ascii=False,
            ),
            created_at=datetime.utcnow(),
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        return {
            "job_id": job.id,
            "checksum_sha256": digest,
            "schema_version": schema_version,
            "package_type": package_type,
            "manifest": manifest,
            "preview": preview,
            "status": "validated",
        }

    def commit_import(
        self,
        db: Session,
        user: User,
        *,
        job_id: int,
        conflict_strategy: str = "reject",
        name: Optional[str] = None,
    ) -> Dict[str, Any]:
        job = db.query(DataJob).filter(DataJob.id == int(job_id)).first()
        if job is None:
            raise FileNotFoundError("导入任务不存在")
        if job.requested_by != user.id and not permission_service.is_admin(user):
            raise PermissionError("无权提交该导入任务")
        opts = json.loads(job.options_json or "{}")
        tmp_path = Path(opts.get("tmp_path") or "")
        if not tmp_path.exists():
            raise FileNotFoundError("临时导入文件已失效，请重新校验")
        data = tmp_path.read_bytes()
        digest = opts.get("checksum_sha256") or self.sha256_bytes(data)
        manifest = opts.get("manifest") or {}
        package_type = str(manifest.get("package_type") or opts.get("asset_type") or "cluster_mission_package")
        asset_name = name or str(manifest.get("task_id") or opts.get("filename") or f"import_{job.id}")

        existing = (
            db.query(DataAsset)
            .filter(DataAsset.name == asset_name, DataAsset.asset_type == package_type)
            .order_by(DataAsset.version.desc())
            .first()
        )
        version = 1
        if existing is not None:
            if conflict_strategy == "reject":
                raise ValueError("数据资产已存在，冲突策略为 reject")
            if conflict_strategy == "overwrite":
                if not permission_service.is_admin(user):
                    raise PermissionError("仅管理员可覆盖导入")
                version = existing.version
            elif conflict_strategy == "new_version":
                version = int(existing.version or 1) + 1
            elif conflict_strategy == "rename":
                asset_name = f"{asset_name}_v{datetime.utcnow().strftime('%Y%m%d%H%M%S')}"
                version = 1
            else:
                raise ValueError("未知冲突策略")

        dest_dir = self.storage_root() / package_type / str(user.id)
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_name = f"{asset_name}_v{version}.clusterpkg"
        dest = dest_dir / dest_name
        shutil.copyfile(tmp_path, dest)
        try:
            tmp_path.unlink()
        except OSError:
            pass

        if conflict_strategy == "overwrite" and existing is not None:
            asset = existing
            asset.storage_path = str(dest)
            asset.file_name = dest_name
            asset.file_size = dest.stat().st_size
            asset.checksum_sha256 = digest
            asset.metadata_json = json.dumps(manifest, ensure_ascii=False)
            asset.status = "ready"
            asset.updated_at = datetime.utcnow()
            asset.version = version
        else:
            asset = DataAsset(
                name=asset_name,
                asset_type=package_type,
                owner_id=user.id,
                source_type="import",
                schema_version=str(manifest.get("schema_version") or "1.0"),
                version=version,
                storage_path=str(dest),
                file_name=dest_name,
                file_size=dest.stat().st_size,
                content_type="application/zip",
                checksum_sha256=digest,
                metadata_json=json.dumps(manifest, ensure_ascii=False),
                status="ready",
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow(),
            )
            db.add(asset)
            db.flush()

        job.status = "completed"
        job.progress = 1.0
        job.result_asset_id = asset.id
        job.completed_at = datetime.utcnow()
        db.commit()
        db.refresh(asset)
        return self.asset_to_dict(asset)

    def register_bytes_asset(
        self,
        db: Session,
        user: User,
        *,
        name: str,
        asset_type: str,
        data: bytes,
        file_name: str,
        metadata: Optional[Dict[str, Any]] = None,
        source_type: str = "export",
    ) -> DataAsset:
        digest = self.sha256_bytes(data)
        dest_dir = self.storage_root() / asset_type / str(user.id)
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / file_name
        dest.write_bytes(data)
        asset = DataAsset(
            name=name,
            asset_type=asset_type,
            owner_id=user.id,
            source_type=source_type,
            schema_version=str((metadata or {}).get("schema_version") or "1.0"),
            version=1,
            storage_path=str(dest),
            file_name=file_name,
            file_size=len(data),
            content_type="application/zip",
            checksum_sha256=digest,
            metadata_json=json.dumps(metadata or {}, ensure_ascii=False),
            status="ready",
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        db.add(asset)
        db.commit()
        db.refresh(asset)
        return asset

    def delete_asset(self, db: Session, asset: DataAsset) -> None:
        path = Path(asset.storage_path)
        asset.status = "deleted"
        db.commit()
        try:
            if path.exists():
                path.unlink()
        except OSError:
            pass

    def create_job(
        self,
        db: Session,
        *,
        job_type: str,
        user: User,
        asset_type: Optional[str] = None,
        options: Optional[Dict[str, Any]] = None,
    ) -> DataJob:
        job = DataJob(
            job_type=job_type,
            requested_by=user.id,
            asset_type=asset_type,
            status="pending",
            progress=0.0,
            options_json=json.dumps(options or {}, ensure_ascii=False),
            created_at=datetime.utcnow(),
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        return job

    def job_to_dict(self, job: DataJob) -> Dict[str, Any]:
        return {
            "id": job.id,
            "job_type": job.job_type,
            "requested_by": job.requested_by,
            "asset_type": job.asset_type,
            "status": job.status,
            "progress": job.progress,
            "source_asset_id": job.source_asset_id,
            "result_asset_id": job.result_asset_id,
            "error_message": job.error_message,
            "created_at": job.created_at.isoformat() if job.created_at else None,
            "started_at": job.started_at.isoformat() if job.started_at else None,
            "completed_at": job.completed_at.isoformat() if job.completed_at else None,
        }

    def scan_cluster_templates(self, db: Session, owner_id: int) -> int:
        """扫描本地集群模板目录并登记元数据（不移动文件）。"""
        templates_root = Path(settings.WEB_ROOT) / "cluster_templates"
        if not templates_root.exists():
            return 0
        count = 0
        for user_dir in templates_root.iterdir():
            if not user_dir.is_dir():
                continue
            for yaml_path in user_dir.glob("*.yaml"):
                name = yaml_path.stem
                existing = (
                    db.query(DataAsset)
                    .filter(
                        DataAsset.asset_type == "cluster_template",
                        DataAsset.storage_path == str(yaml_path.resolve()),
                    )
                    .first()
                )
                if existing:
                    continue
                digest = self.sha256_file(yaml_path)
                db.add(
                    DataAsset(
                        name=name,
                        asset_type="cluster_template",
                        owner_id=owner_id,
                        source_type="scan",
                        schema_version="1.0",
                        version=1,
                        storage_path=str(yaml_path.resolve()),
                        file_name=yaml_path.name,
                        file_size=yaml_path.stat().st_size,
                        content_type="application/x-yaml",
                        checksum_sha256=digest,
                        metadata_json=json.dumps({"scanned": True}, ensure_ascii=False),
                        status="ready",
                        created_at=datetime.utcnow(),
                        updated_at=datetime.utcnow(),
                    )
                )
                count += 1
        if count:
            db.commit()
        return count


data_asset_service = DataAssetService()
