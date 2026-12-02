from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

import yaml


_SAFE_NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_\-]{0,63}$")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_template_name(name: str) -> str:
    safe = (name or "").strip()
    if not _SAFE_NAME_RE.match(safe):
        raise ValueError("模板名仅允许字母/数字/下划线/短横线，且长度 1-64")
    return safe


def _repo_data_dir() -> Path:
    # .../web/backend/app/services -> .../web/backend/data
    return Path(__file__).resolve().parents[2] / "data"


def _user_template_dir(user_id: int) -> Path:
    return _repo_data_dir() / "cluster_templates" / f"user_{int(user_id)}"


@dataclass(frozen=True)
class ClusterTemplateIndexItem:
    name: str
    updated_at: str


class ClusterTemplateStore:
    def list_templates(self, user_id: int) -> List[ClusterTemplateIndexItem]:
        root = _user_template_dir(user_id)
        if not root.exists():
            return []
        items: List[ClusterTemplateIndexItem] = []
        for path in root.glob("*.yaml"):
            try:
                stat = path.stat()
                updated = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
            except Exception:
                updated = _now_iso()
            items.append(ClusterTemplateIndexItem(name=path.stem, updated_at=updated))
        items.sort(key=lambda x: x.updated_at, reverse=True)
        return items

    def save_template(self, user_id: int, name: str, payload: Dict[str, Any]) -> ClusterTemplateIndexItem:
        safe_name = _safe_template_name(name)
        root = _user_template_dir(user_id)
        root.mkdir(parents=True, exist_ok=True)

        # Keep YAML stable and human-friendly.
        yaml_text = yaml.safe_dump(
            payload,
            allow_unicode=True,
            sort_keys=False,
            default_flow_style=False,
        )
        path = root / f"{safe_name}.yaml"
        path.write_text(yaml_text, encoding="utf-8")
        return ClusterTemplateIndexItem(name=safe_name, updated_at=_now_iso())

    def load_template(self, user_id: int, name: str) -> Tuple[ClusterTemplateIndexItem, Dict[str, Any], str]:
        safe_name = _safe_template_name(name)
        path = _user_template_dir(user_id) / f"{safe_name}.yaml"
        if not path.exists():
            raise FileNotFoundError("模板不存在")

        yaml_text = path.read_text(encoding="utf-8")
        data = yaml.safe_load(yaml_text)
        if not isinstance(data, dict):
            raise ValueError("模板内容无效：不是对象结构")
        try:
            stat = path.stat()
            updated = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
        except Exception:
            updated = _now_iso()
        return ClusterTemplateIndexItem(name=safe_name, updated_at=updated), data, yaml_text

    def delete_template(self, user_id: int, name: str) -> None:
        safe_name = _safe_template_name(name)
        path = _user_template_dir(user_id) / f"{safe_name}.yaml"
        if not path.exists():
            raise FileNotFoundError("模板不存在")
        path.unlink()

    def rename_template(self, user_id: int, old_name: str, new_name: str) -> ClusterTemplateIndexItem:
        safe_old = _safe_template_name(old_name)
        safe_new = _safe_template_name(new_name)
        root = _user_template_dir(user_id)
        src = root / f"{safe_old}.yaml"
        dst = root / f"{safe_new}.yaml"
        if not src.exists():
            raise FileNotFoundError("模板不存在")
        if dst.exists():
            raise FileExistsError("目标模板名已存在")
        root.mkdir(parents=True, exist_ok=True)
        src.replace(dst)
        return ClusterTemplateIndexItem(name=safe_new, updated_at=_now_iso())

