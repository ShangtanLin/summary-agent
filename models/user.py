# models/user.py
"""
用户 ORM 模型。

用于用户信息存储和管理。
"""

import uuid
from datetime import datetime
from typing import Optional
from enum import Enum
from sqlalchemy import String, Text, func
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.dialects.postgresql import JSONB, ENUM

from config.pg_config import Base


# ==================== 枚举类型 ====================
class UserStatus(str, Enum):
    """用户状态"""
    ACTIVE = "active"
    DELETED = "deleted"


# PostgreSQL 枚举类型
user_status_enum = ENUM(
    "active", "deleted",
    name="user_status",
    create_type=False
)


# ==================== 用户表 ====================
class User(Base):
    """用户表"""
    __tablename__ = "users"

    # user_id 作为主键（UUID）
    user_id: Mapped[str] = mapped_column(
        String(128),
        primary_key=True,
        default=lambda: str(uuid.uuid4())
    )

    # 基本信息
    phone: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    avatar_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)

    # 用户偏好
    preferences: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)

    # 状态
    status: Mapped[UserStatus] = mapped_column(
        user_status_enum,
        nullable=False,
        default=UserStatus.ACTIVE
    )

    # 时间戳
    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(),
        nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False
    )

    def __repr__(self) -> str:
        return f"<User(user_id={self.user_id}, phone={self.phone}, username={self.username})>"