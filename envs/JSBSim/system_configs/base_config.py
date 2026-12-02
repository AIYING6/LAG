import logging
from dataclasses import dataclass
from copy import deepcopy
from typing import Any, Dict, List, Optional, Tuple


logger = logging.getLogger(__name__)


@dataclass
class ConfigField:
    name: str
    type: type
    default: Any
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    choices: Optional[List[Any]] = None
    description: str = ""
    category: str = ""
    unit: str = ""


class BaseConfig:
    """Validated configuration object with schema metadata."""

    _field_metadata: Dict[str, ConfigField] = {}

    def __init__(self, **kwargs):
        self._values: Dict[str, Any] = {}
        for field_name, field_meta in self._field_metadata.items():
            self._values[field_name] = deepcopy(field_meta.default)
        unknown_keys = [field_name for field_name in kwargs if field_name not in self._values]
        if unknown_keys:
            logger.warning("Unknown config keys ignored: %s", ", ".join(sorted(unknown_keys)))
        for field_name, value in kwargs.items():
            if field_name not in self._values:
                continue
            self._set_value(field_name, value)

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            return object.__getattribute__(self, name)
        values = object.__getattribute__(self, "_values")
        if name in values:
            return values[name]
        raise AttributeError(f"Unknown config field: {name}")

    def __setattr__(self, name: str, value: Any) -> None:
        if name.startswith("_"):
            object.__setattr__(self, name, value)
            return
        try:
            values = object.__getattribute__(self, "_values")
        except AttributeError:
            object.__setattr__(self, name, value)
            return
        if name in values:
            self._set_value(name, value)
        else:
            object.__setattr__(self, name, value)

    def get(self, name: str, default: Any = None) -> Any:
        return self._values.get(name, default)

    def set(self, name: str, value: Any) -> None:
        if name not in self._values:
            raise KeyError(f"Unknown config field: {name}")
        self._set_value(name, value)

    def update(self, values: Dict[str, Any]) -> None:
        for name, value in values.items():
            if name in self._values:
                self._set_value(name, value)

    def to_dict(self) -> Dict[str, Any]:
        return deepcopy(self._values)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "BaseConfig":
        return cls(**data)

    def validate_all(self) -> List[str]:
        errors = []
        for name, value in self._values.items():
            valid, error = self._validate_field(name, value)
            if not valid:
                errors.append(error)
        return errors

    def _set_value(self, name: str, value: Any) -> None:
        valid, error = self._validate_field(name, value)
        if not valid:
            raise ValueError(error)
        self._values[name] = deepcopy(value)

    def _validate_field(self, name: str, value: Any) -> Tuple[bool, str]:
        if name not in self._field_metadata:
            return True, ""
        meta = self._field_metadata[name]
        if value is None:
            if meta.default is None:
                return True, ""
            return False, f"{name}: expected {meta.type.__name__}, got None"

        if meta.type in (int, float):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return False, f"{name}: expected {meta.type.__name__}, got {type(value).__name__}"
        elif not isinstance(value, meta.type):
            return False, f"{name}: expected {meta.type.__name__}, got {type(value).__name__}"

        if isinstance(value, (int, float)):
            if meta.min_value is not None and value < meta.min_value:
                return False, f"{name}: value {value} < min {meta.min_value}"
            if meta.max_value is not None and value > meta.max_value:
                return False, f"{name}: value {value} > max {meta.max_value}"

        if meta.choices is not None and value not in meta.choices:
            return False, f"{name}: value {value} not in {meta.choices}"
        return True, ""
