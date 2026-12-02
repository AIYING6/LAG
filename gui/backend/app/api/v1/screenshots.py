"""页面截图保存 API"""

from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pydantic import BaseModel

from app.api.deps import get_current_user
from app.models.user import User

router = APIRouter()

SCREENSHOT_DIR = Path(__file__).resolve().parents[3] / "uploads" / "screenshots"
SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)

MAX_SCREENSHOT_BYTES = 20 * 1024 * 1024  # 20MB


class ScreenshotSaveResponse(BaseModel):
    filename: str
    path: str
    url: str


@router.post("", response_model=ScreenshotSaveResponse)
async def save_screenshot(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
):
    """将前端截图保存到后端指定目录 uploads/screenshots。"""
    content = await file.read()
    if not content:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="截图内容为空")
    if len(content) > MAX_SCREENSHOT_BYTES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="截图文件过大")
    if not content.startswith(b"\x89PNG\r\n\x1a\n"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="仅支持 PNG 截图")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"battlefield_{stamp}_{current_user.id}.png"
    filepath = SCREENSHOT_DIR / filename
    filepath.write_bytes(content)

    return ScreenshotSaveResponse(
        filename=filename,
        path=str(filepath),
        url=f"/uploads/screenshots/{filename}",
    )
