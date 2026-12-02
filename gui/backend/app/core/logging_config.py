"""
日志配置
"""
import logging
import sys
from pathlib import Path

from loguru import logger

from app.core.config import settings


class InterceptHandler(logging.Handler):
    """将标准库 logging 记录转发到 loguru（控制台 + cac_web_*.log）。"""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            level = logger.level(record.levelname).name
        except ValueError:
            level = record.levelno

        frame, depth = sys._getframe(), 0
        while frame:
            filename = frame.f_code.co_filename
            if depth > 0 and filename not in (logging.__file__,):
                break
            frame = frame.f_back
            depth += 1

        logger.opt(depth=depth, exception=record.exc_info).log(level, record.getMessage())


def _bridge_stdlib_logging() -> None:
    """Attach InterceptHandler to the root logger so stdlib loggers share loguru sinks."""
    log_level = logging.DEBUG if settings.DEBUG else logging.INFO
    root = logging.getLogger()
    root.handlers = [InterceptHandler()]
    root.setLevel(log_level)

    for name in ("uvicorn", "uvicorn.access"):
        std_logger = logging.getLogger(name)
        std_logger.handlers = []
        std_logger.propagate = True
        std_logger.setLevel(log_level)

    # uvicorn 将 WebSocket 帧级日志写入 uvicorn.error，DEBUG 下会刷屏 battlefield_state
    uvicorn_error = logging.getLogger("uvicorn.error")
    uvicorn_error.handlers = []
    uvicorn_error.propagate = True
    uvicorn_error.setLevel(logging.INFO)

    # 直接使用 websockets 库时的 wire-level 日志
    for name in ("websockets", "websockets.protocol", "websockets.server"):
        noisy = logging.getLogger(name)
        noisy.handlers = []
        noisy.propagate = True
        noisy.setLevel(logging.WARNING)


def _ensure_utf8_console_output() -> None:
    """Best-effort UTF-8 console output to reduce mojibake on Windows."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8")
            except (OSError, ValueError):
                # Ignore non-interactive streams or unsupported environments.
                pass


def setup_logging():
    """配置日志系统"""
    _ensure_utf8_console_output()

    # 确保日志目录存在
    log_dir = settings.LOGS_DIR
    log_dir.mkdir(parents=True, exist_ok=True)

    # 移除默认处理器
    logger.remove()

    console_level = "DEBUG" if settings.DEBUG else "INFO"

    # 控制台输出
    logger.add(
        sys.stdout,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>",
        level=console_level,
    )

    # 文件输出
    logger.add(
        log_dir / "cac_web_{time:YYYY-MM-DD}.log",
        rotation="00:00",  # 每天轮换
        retention="30 days",  # 保留30天
        compression="zip",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}",
        level="INFO",
    )

    # 错误日志单独记录
    logger.add(
        log_dir / "cac_web_error_{time:YYYY-MM-DD}.log",
        rotation="00:00",
        retention="30 days",
        compression="zip",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}",
        level="ERROR",
    )

    _bridge_stdlib_logging()

    logger.info("日志系统初始化完成")
