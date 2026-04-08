# services/user_service.py
"""
用户服务层。

处理用户注册、登录、信息管理等业务逻辑。
"""

import uuid
from typing import Optional
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from passlib.context import CryptContext

from config import pg_config
from models.user import User, UserStatus
from schemas.user import RegisterRequest, UpdateUserRequest


# 密码哈希上下文
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


class UserService:
    """用户服务"""

    def hash_password(self, password: str) -> str:
        """生成密码哈希"""
        return pwd_context.hash(password)

    def verify_password(self, plain_password: str, hashed_password: str) -> bool:
        """验证密码"""
        return pwd_context.verify(plain_password, hashed_password)

    async def create_user(self, request: RegisterRequest) -> User:
        """
        创建新用户。

        Args:
            request: 注册请求

        Returns:
            新创建的 User 对象

        Raises:
            ValueError: 手机号已存在
        """
        async with pg_config.async_session_factory() as session:
            # 检查手机号是否已存在
            existing_phone = await session.execute(
                select(User).where(User.phone == request.phone)
            )
            if existing_phone.scalar_one_or_none():
                raise ValueError("手机号已注册")

            # 创建用户，用户名默认用手机号
            user = User(
                user_id=str(uuid.uuid4()),
                phone=request.phone,
                username=request.phone,
                password_hash=self.hash_password(request.password),
                status=UserStatus.ACTIVE
            )
            session.add(user)
            await session.commit()
            await session.refresh(user)
            return user

    async def get_user_by_phone(self, phone: str) -> Optional[User]:
        """按手机号查询用户"""
        async with pg_config.async_session_factory() as session:
            result = await session.execute(
                select(User).where(User.phone == phone, User.status == UserStatus.ACTIVE)
            )
            return result.scalar_one_or_none()

    async def get_user_by_id(self, user_id: str) -> Optional[User]:
        """按 ID 查询用户"""
        async with pg_config.async_session_factory() as session:
            result = await session.execute(
                select(User).where(User.user_id == user_id, User.status == UserStatus.ACTIVE)
            )
            return result.scalar_one_or_none()

    async def update_user(self, user_id: str, request: UpdateUserRequest) -> Optional[User]:
        """
        更新用户信息。

        Args:
            user_id: 用户ID
            request: 更新请求

        Returns:
            更新后的 User 对象，若用户不存在则返回 None
        """
        async with pg_config.async_session_factory() as session:
            result = await session.execute(
                select(User).where(User.user_id == user_id, User.status == UserStatus.ACTIVE)
            )
            user = result.scalar_one_or_none()
            if not user:
                return None

            # 检查用户名是否与其他用户冲突
            if request.username:
                existing = await session.execute(
                    select(User).where(User.username == request.username, User.user_id != user_id)
                )
                if existing.scalar_one_or_none():
                    raise ValueError("用户名已被使用")

            # 更新字段
            if request.username:
                user.username = request.username
            if request.avatar_url:
                user.avatar_url = request.avatar_url
            if request.preferences:
                user.preferences = request.preferences

            await session.commit()
            await session.refresh(user)
            return user

    async def delete_user(self, user_id: str) -> bool:
        """软删除用户"""
        async with pg_config.async_session_factory() as session:
            result = await session.execute(
                update(User)
                .where(User.user_id == user_id, User.status == UserStatus.ACTIVE)
                .values(status=UserStatus.DELETED)
            )
            await session.commit()
            return result.rowcount > 0

    async def login(self, phone: str, password: str) -> Optional[User]:
        """
        用户登录验证。

        Args:
            phone: 手机号
            password: 密码

        Returns:
            验证成功返回 User 对象，失败返回 None
        """
        user = await self.get_user_by_phone(phone)
        if not user:
            return None

        if not self.verify_password(password, user.password_hash):
            return None

        return user


# 全局单例
user_service = UserService()