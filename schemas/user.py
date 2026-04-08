# schemas/user.py
"""
用户相关请求/响应模型。
"""

from pydantic import BaseModel, Field
from typing import Optional


class RegisterRequest(BaseModel):
    """注册请求"""
    phone: str = Field(..., description="手机号", min_length=11, max_length=11)
    password: str = Field(..., description="密码", min_length=6, max_length=128)


class LoginRequest(BaseModel):
    """登录请求"""
    phone: str = Field(..., description="手机号", min_length=11, max_length=11)
    password: str = Field(..., description="密码")


class UserResponse(BaseModel):
    """用户信息响应"""
    user_id: str
    phone: str
    username: str
    avatar_url: Optional[str] = None
    preferences: Optional[dict] = None
    created_at: str


class UpdateUserRequest(BaseModel):
    """更新用户信息请求"""
    username: Optional[str] = Field(None, description="用户名", min_length=2, max_length=64)
    avatar_url: Optional[str] = Field(None, description="头像URL", max_length=512)
    preferences: Optional[dict] = Field(None, description="用户偏好")


class LoginResponse(BaseModel):
    """登录响应"""
    user_id: str
    username: str