import json
import os
from copy import deepcopy
from typing import Any, Dict, List, Optional, Type

from .base_config import BaseConfig


class ConfigManager:
    """Per-environment configuration registry (not a global singleton)."""

    def __init__(self):
        self._configs: Dict[str, Dict[str, BaseConfig]] = {}
        self._config_classes: Dict[str, Type[BaseConfig]] = {}

    def register_config_class(self, category: str, config_class: Type[BaseConfig]) -> None:
        self._config_classes[category] = config_class
        self._configs.setdefault(category, {})

    def register(self, category: str, name: str, config: BaseConfig) -> None:
        errors = config.validate_all()
        if errors:
            raise ValueError(f"Invalid config {category}/{name}: {errors[0]}")
        self._configs.setdefault(category, {})[name] = config

    def get(self, category: str, name: str) -> Optional[BaseConfig]:
        return self._configs.get(category, {}).get(name)

    def get_all(self, category: str) -> Dict[str, BaseConfig]:
        return deepcopy(self._configs.get(category, {}))

    def has(self, category: str, name: str) -> bool:
        return name in self._configs.get(category, {})

    def update_config(self, category: str, name: str, values: Dict[str, Any]) -> None:
        config = self.get(category, name)
        if config is None:
            raise KeyError(f"Config not found: {category}/{name}")
        config.update(values)
        errors = config.validate_all()
        if errors:
            raise ValueError(errors[0])

    def export_all(self) -> Dict[str, Any]:
        return {
            category: {name: config.to_dict() for name, config in configs.items()}
            for category, configs in self._configs.items()
        }

    def import_all(self, data: Dict[str, Any], merge: bool = True) -> List[str]:
        errors: List[str] = []
        for category, configs in data.items():
            if category not in self._config_classes:
                errors.append(f"Unknown category: {category}")
                continue
            config_class = self._config_classes[category]
            for name, payload in configs.items():
                try:
                    if merge and self.has(category, name):
                        self.update_config(category, name, payload)
                    else:
                        self.register(category, name, config_class.from_dict(payload))
                except (ValueError, KeyError) as exc:
                    errors.append(f"{category}/{name}: {exc}")
        return errors

    def save_to_file(self, filepath: str) -> None:
        os.makedirs(os.path.dirname(filepath) or ".", exist_ok=True)
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(self.export_all(), f, indent=2, ensure_ascii=False)

    def load_from_file(self, filepath: str, merge: bool = True) -> List[str]:
        if not os.path.exists(filepath):
            return [f"File not found: {filepath}"]
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
        if "configs" in data:
            data = data["configs"]
        return self.import_all(data, merge=merge)
