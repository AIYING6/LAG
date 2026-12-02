"""
用户相关Schema
"""
from typing import Optional, List
from datetime import datetime
from pydantic import BaseModel, EmailStr, Field


class UserBase(BaseModel):
    """用户基础"""
    username: str
    email: Optional[EmailStr] = None


class UserResponse(BaseModel):
    """用户响应"""
    id: int
    username: str
    email: Optional[str] = None
    full_name: Optional[str] = None
    role: str
    is_active: bool
    is_verified: bool = False
    avatar: Optional[str] = None
    bio: Optional[str] = None
    phone: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    last_login_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True


class UserUpdate(BaseModel):
    """用户更新"""
    email: Optional[EmailStr] = None
    full_name: Optional[str] = Field(None, max_length=100)
    bio: Optional[str] = Field(None, max_length=500)
    phone: Optional[str] = Field(None, max_length=20)
    avatar: Optional[str] = None
    role: Optional[str] = None  # 仅管理员可修改
    is_active: Optional[bool] = None  # 仅管理员可修改


class UserPasswordChange(BaseModel):
    """修改密码"""
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=6, max_length=50)


class UserList(BaseModel):
    """用户列表"""
    users: List[UserResponse]
    total: int


class UserCreateByAdmin(BaseModel):
    """管理员创建用户"""
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=6, max_length=50)
    email: Optional[EmailStr] = None
    full_name: Optional[str] = Field(None, max_length=100)
    role: str = Field(default="user")
    is_active: bool = Field(default=True)


class UserResetPassword(BaseModel):
    """管理员重置用户密码"""
    new_password: str = Field(..., min_length=6, max_length=50)


class EmailVerificationRequestResponse(BaseModel):
    """邮箱验证链接生成响应"""
    message: str
    token: Optional[str] = None
    expires_in: Optional[int] = None
