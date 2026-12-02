"""
用户管理API
"""
import os
import uuid
from typing import List, Optional
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_current_user
from app.api.permissions import require_permission
from app.core.config import settings
from app.core.permission_codes import SYSTEM_USER_READ, SYSTEM_USER_WRITE
from app.core.security import get_password_hash, verify_password, decode_token, create_email_verify_token
from app.models.user import User
from app.models.training import TrainingTask, TrainingEpisode, Checkpoint
from app.models.scenario import Scenario
from app.schemas.user import (
    UserResponse,
    UserUpdate,
    UserPasswordChange,
    UserCreateByAdmin,
    UserResetPassword,
    EmailVerificationRequestResponse,
)
from app.services.permission_service import permission_service

router = APIRouter()

# 头像上传目录 - 位于 web/backend/uploads/avatars
BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
AVATAR_UPLOAD_DIR = os.path.join(BACKEND_DIR, "uploads", "avatars")
os.makedirs(AVATAR_UPLOAD_DIR, exist_ok=True)

# 允许的图片格式
ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5MB
VALID_ROLES = {"user", "developer", "admin"}

# 内容类型到安全扩展名的映射（避免信任客户端 filename）
CONTENT_TYPE_TO_EXT = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/gif": "gif",
    "image/webp": "webp",
}


def detect_image_type(content: bytes) -> Optional[str]:
    """根据文件魔数识别图片类型，避免仅信任客户端 content-type。"""
    if not content or len(content) < 12:
        return None
    # JPEG
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    # PNG
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    # GIF
    if content[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    # WEBP: RIFF .... WEBP
    if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return "image/webp"
    return None


@router.get("/me", response_model=UserResponse)
def get_current_user_profile(current_user: User = Depends(get_current_user)):
    """获取当前用户信息"""
    return current_user


@router.put("/me", response_model=UserResponse)
def update_current_user_profile(
    user_update: UserUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """更新当前用户信息"""
    update_data = user_update.model_dump(exclude_unset=True)

    # 不允许通过资料更新接口直接修改头像字段（使用专用头像上传/删除接口）
    update_data.pop("avatar", None)
    
    # 普通用户不能修改角色和激活状态
    if current_user.role != "admin":
        update_data.pop("role", None)
        update_data.pop("is_active", None)
    else:
        # 管理员也需要校验角色合法性
        if "role" in update_data and update_data["role"] is not None:
            if update_data["role"] not in VALID_ROLES:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"无效的角色，可选值: {', '.join(sorted(VALID_ROLES))}"
                )
    
    # 如果更新邮箱，检查是否已被使用
    if "email" in update_data and update_data["email"]:
        existing = db.query(User).filter(
            User.email == update_data["email"],
            User.id != current_user.id
        ).first()
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="邮箱已被其他用户使用"
            )

    # 邮箱变更后需要重新验证
    if "email" in update_data and update_data.get("email") != current_user.email:
        current_user.is_verified = False
    
    for field, value in update_data.items():
        setattr(current_user, field, value)
    
    db.commit()
    db.refresh(current_user)
    
    return current_user


@router.post("/me/verify-email/request", response_model=EmailVerificationRequestResponse)
def request_email_verification(
    current_user: User = Depends(get_current_user),
):
    """生成邮箱验证 token（开发/内网环境可直接用于前端跳转验证）。"""
    if not current_user.email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="请先设置邮箱后再进行验证"
        )

    if current_user.is_verified:
        return {"message": "邮箱已验证，无需重复操作"}

    token = create_email_verify_token(user_id=current_user.id, email=current_user.email)
    expires_in = int(settings.EMAIL_VERIFY_TOKEN_EXPIRE_HOURS * 3600)

    # 尝试发送验证邮件
    from app.services.email_service import send_verification_email, is_smtp_configured
    email_sent = send_verification_email(
        to_email=current_user.email,
        username=current_user.username,
        verify_token=token,
        frontend_base_url=settings.FRONTEND_BASE_URL,
    )

    if email_sent:
        return {"message": "验证邮件已发送到您的邮箱", "expires_in": expires_in}
    elif is_smtp_configured():
        return {"message": "邮件发送失败，请稍后重试", "token": token, "expires_in": expires_in}
    else:
        # SMTP 未配置：开发模式，返回 token 供手动验证
        return {"message": "验证链接已生成（SMTP未配置，开发模式）", "token": token, "expires_in": expires_in}


@router.get("/verify-email", response_model=UserResponse)
def verify_email(
    token: str = Query(..., description="邮箱验证 token"),
    db: Session = Depends(get_db),
):
    """验证邮箱（无需登录，凭 token 即可）。"""
    payload = decode_token(token)
    if payload is None or payload.get("type") != "email_verify":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="无效或已过期的验证链接"
        )

    user_id_str: Optional[str] = payload.get("sub")
    email: Optional[str] = payload.get("email")

    try:
        user_id = int(user_id_str) if user_id_str is not None else None
    except (TypeError, ValueError):
        user_id = None

    if not user_id or not email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="无效或已过期的验证链接"
        )

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="用户不存在"
        )

    # 邮箱发生变更时，旧链接应失效
    if not user.email or user.email != email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="邮箱已变更，请重新申请验证链接"
        )

    if not user.is_verified:
        user.is_verified = True
        db.commit()
        db.refresh(user)

    return user


@router.post("/me/password")
def change_password(
    password_data: UserPasswordChange,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """修改当前用户密码"""
    # 验证当前密码
    if not verify_password(password_data.current_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="当前密码错误"
        )
    
    # 更新密码
    current_user.hashed_password = get_password_hash(password_data.new_password)
    db.commit()
    
    return {"message": "密码修改成功"}


@router.post("/me/avatar", response_model=UserResponse)
async def upload_avatar(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """上传用户头像"""
    # 读取文件内容
    content = await file.read()
    
    # 验证文件大小
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="文件大小不能超过 5MB"
        )

    # 验证文件内容是否为合法图片（基于魔数识别）
    detected_type = detect_image_type(content)
    if detected_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="不支持的图片格式，请上传 JPG、PNG、GIF 或 WebP 格式"
        )
    
    # 生成唯一文件名
    ext = CONTENT_TYPE_TO_EXT.get(detected_type, "jpg")
    filename = f"{current_user.id}_{uuid.uuid4().hex[:8]}.{ext}"
    filepath = os.path.join(AVATAR_UPLOAD_DIR, filename)
    
    # 删除旧头像文件
    if current_user.avatar and current_user.avatar.startswith("/uploads/avatars/"):
        old_filename = current_user.avatar.split("/")[-1]
        old_filepath = os.path.join(AVATAR_UPLOAD_DIR, old_filename)
        if os.path.exists(old_filepath):
            os.remove(old_filepath)
    
    # 保存新头像
    with open(filepath, "wb") as f:
        f.write(content)
    
    # 更新用户头像URL
    current_user.avatar = f"/uploads/avatars/{filename}"
    db.commit()
    db.refresh(current_user)
    
    return current_user


@router.delete("/me/avatar", response_model=UserResponse)
def delete_avatar(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """删除用户头像"""
    if current_user.avatar and current_user.avatar.startswith("/uploads/avatars/"):
        filename = current_user.avatar.split("/")[-1]
        filepath = os.path.join(AVATAR_UPLOAD_DIR, filename)
        if os.path.exists(filepath):
            os.remove(filepath)
    
    current_user.avatar = None
    db.commit()
    db.refresh(current_user)
    
    return current_user


@router.get("/", response_model=List[UserResponse])
def list_users(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(SYSTEM_USER_READ)),
):
    """获取用户列表（需 system.user.read）"""
    users = db.query(User).offset(skip).limit(limit).all()
    return users


@router.post("/", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user_by_admin(
    user_in: UserCreateByAdmin,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(SYSTEM_USER_WRITE)),
):
    """创建用户（需 system.user.write）"""
    # 检查用户名是否已存在
    existing_user = db.query(User).filter(User.username == user_in.username).first()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="用户名已存在"
        )
    
    # 检查邮箱是否已存在
    if user_in.email:
        existing_email = db.query(User).filter(User.email == user_in.email).first()
        if existing_email:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="邮箱已被使用"
            )
    
    # 验证角色
    if user_in.role not in VALID_ROLES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"无效的角色，可选值: {', '.join(sorted(VALID_ROLES))}"
        )
    
    # 创建用户
    user = User(
        username=user_in.username,
        email=user_in.email,
        hashed_password=get_password_hash(user_in.password),
        full_name=user_in.full_name,
        role=user_in.role,
        is_active=user_in.is_active,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    
    return user


@router.get("/{user_id}", response_model=UserResponse)
def get_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """获取用户详情"""
    can_list = permission_service.is_admin(current_user) or permission_service.has_permission(
        db, current_user, SYSTEM_USER_READ
    )
    if not can_list and current_user.id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="权限不足"
        )
    
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="用户不存在"
        )
    
    return user


@router.put("/{user_id}", response_model=UserResponse)
def update_user(
    user_id: int,
    user_update: UserUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """更新用户信息"""
    can_write = permission_service.is_admin(current_user) or permission_service.has_permission(
        db, current_user, SYSTEM_USER_WRITE
    )
    # 普通用户只能更新自己；具备 write 可更新他人
    if not can_write and current_user.id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="权限不足"
        )
    
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="用户不存在"
        )
    
    # 更新字段
    update_data = user_update.model_dump(exclude_unset=True)

    # 不允许通过资料更新接口直接修改头像字段（使用专用头像上传/删除接口）
    update_data.pop("avatar", None)
    
    # 无 user.write 不能修改角色和激活状态
    if not can_write:
        update_data.pop("role", None)
        update_data.pop("is_active", None)
    else:
        if "role" in update_data and update_data["role"] is not None:
            if update_data["role"] not in VALID_ROLES:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"无效的角色，可选值: {', '.join(sorted(VALID_ROLES))}"
                )
    
    # 如果更新邮箱，检查是否已被使用
    if "email" in update_data and update_data["email"]:
        existing = db.query(User).filter(
            User.email == update_data["email"],
            User.id != user.id
        ).first()
        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="邮箱已被其他用户使用"
            )

    # 邮箱变更后需要重新验证
    if "email" in update_data and update_data.get("email") != user.email:
        user.is_verified = False
    
    for field, value in update_data.items():
        setattr(user, field, value)
    
    db.commit()
    db.refresh(user)
    
    return user


@router.delete("/{user_id}")
def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(SYSTEM_USER_WRITE)),
):
    """删除用户（需 system.user.write）"""
    if current_user.id == user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="不能删除自己"
        )
    
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="用户不存在"
        )

    # 删除头像文件（避免遗留无主文件）
    if user.avatar and user.avatar.startswith("/uploads/avatars/"):
        filename = user.avatar.split("/")[-1]
        filepath = os.path.join(AVATAR_UPLOAD_DIR, filename)
        if os.path.exists(filepath):
            os.remove(filepath)

    # 为兼容不同数据库（PostgreSQL/MySQL 默认强制外键约束），这里显式清理关联数据
    # 仅做“同用户数据”的级联删除，避免遗留孤儿记录
    try:
        task_ids = [row[0] for row in db.query(TrainingTask.id).filter(TrainingTask.user_id == user_id).all()]

        if task_ids:
            # 先删除子表，避免外键冲突
            db.query(TrainingEpisode).filter(TrainingEpisode.task_id.in_(task_ids)).delete(synchronize_session=False)
            db.query(Checkpoint).filter(Checkpoint.task_id.in_(task_ids)).delete(synchronize_session=False)

        db.query(TrainingTask).filter(TrainingTask.user_id == user_id).delete(synchronize_session=False)
        db.query(Scenario).filter(Scenario.user_id == user_id).delete(synchronize_session=False)

        db.delete(user)
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="删除用户失败"
        )

    return {"message": "用户已删除"}


@router.post("/{user_id}/reset-password")
def reset_user_password(
    user_id: int,
    password_data: UserResetPassword,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(SYSTEM_USER_WRITE)),
):
    """重置用户密码（需 system.user.write）"""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="用户不存在"
        )
    
    # 更新密码
    user.hashed_password = get_password_hash(password_data.new_password)
    db.commit()
    
    return {"message": f"用户 {user.username} 的密码已重置"}
