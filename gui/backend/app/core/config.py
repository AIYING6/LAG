"""
应用配置管理
"""
from pathlib import Path
from typing import List, Optional

from pydantic import field_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """应用配置"""
    
    # 项目信息
    PROJECT_NAME: str = "CAC空战仿真平台"
    VERSION: str = "1.0.0"
    DEBUG: bool = True
    LAG_USE_SESSION_RUNNER: bool = True

    @field_validator("DEBUG", "LAG_USE_SESSION_RUNNER", mode="before")
    @classmethod
    def _parse_bool(cls, value):
        """Accept common mode strings in env vars (e.g. DEBUG=release)."""
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in {"1", "true", "yes", "on", "debug", "dev", "development"}:
                return True
            if normalized in {"0", "false", "no", "off", "release", "prod", "production"}:
                return False
        return value
    
    # 服务器配置
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    API_V1_PREFIX: str = "/api/v1"
    
    # CORS配置
    CORS_ORIGINS: List[str] = [
        "http://localhost:3000",
        "http://localhost:3001",
        "http://localhost:5173",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:3001",
        "http://127.0.0.1:5173",
    ]
    
    # 数据库配置
    DATABASE_URL: str = "sqlite:///./cac.db"
    # 是否在启动时自动执行数据库迁移（Alembic upgrade head）
    AUTO_MIGRATE: bool = False
    
    # JWT认证配置
    SECRET_KEY: str = "cac-secret-key-change-in-production"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24小时
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    EMAIL_VERIFY_TOKEN_EXPIRE_HOURS: int = 24

    # SMTP 邮件配置（可选，未配置时邮箱验证退化为日志输出）
    SMTP_HOST: Optional[str] = None
    SMTP_PORT: int = 587
    SMTP_USERNAME: Optional[str] = None
    SMTP_PASSWORD: Optional[str] = None
    SMTP_FROM_EMAIL: Optional[str] = None
    SMTP_FROM_NAME: str = "CAC空战仿真平台"
    SMTP_USE_TLS: bool = True
    FRONTEND_BASE_URL: str = "http://localhost:3001"

    # 默认管理员配置（首次启动初始化）
    CREATE_DEFAULT_ADMIN: bool = True
    DEFAULT_ADMIN_USERNAME: str = "admin"
    DEFAULT_ADMIN_EMAIL: str = "admin@cac.local"
    DEFAULT_ADMIN_PASSWORD: Optional[str] = None
    
    # 路径配置
    @property
    def PROJECT_ROOT(self) -> Path:
        """CAC项目根目录"""
        return Path(__file__).parent.parent.parent.parent.parent.resolve()
    
    @property
    def WEB_ROOT(self) -> Path:
        """Web/GUI 模块根目录（LAG: gui/）"""
        return self.PROJECT_ROOT / "gui"

    @property
    def CHECKPOINTS_DIR(self) -> Path:
        """模型检查点目录"""
        return self.PROJECT_ROOT / "checkpoints"
    
    @property
    def LOGS_DIR(self) -> Path:
        """日志目录"""
        return self.WEB_ROOT / "logs"
    
    def validate_production(self) -> None:
        """验证生产环境必要配置"""
        if not self.DEBUG and self.SECRET_KEY == "cac-secret-key-change-in-production":
            raise ValueError(
                "生产环境（DEBUG=False）必须配置 SECRET_KEY！\n"
                "请在 .env 文件中设置: SECRET_KEY=<your-secret-key>\n"
                "可使用命令生成: python -c \"import secrets; print(secrets.token_hex(32))\""
            )

    class Config:
        env_file = ".env"
        case_sensitive = True


settings = Settings()
# 生产环境启动时校验
settings.validate_production()
