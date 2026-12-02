"""
业务服务层
"""

__all__ = ["TrainingService"]


def __getattr__(name: str):
    if name == "TrainingService":
        from app.services.training_service import TrainingService

        return TrainingService
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
