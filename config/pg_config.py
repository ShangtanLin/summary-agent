# config/pg_config.py
"""
PostgreSQL 数据库连接配置。

用于对话记录的长期持久化存储，配合 Redis 实现双写策略。
"""

import os
from dotenv import load_dotenv
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase

load_dotenv()

# 数据库连接配置
PG_HOST = os.getenv("PG_HOST", "localhost")
PG_PORT = os.getenv("PG_PORT", "5432")
PG_USER = os.getenv("PG_USER", "postgres")
PG_PASSWORD = os.getenv("PG_PASSWORD", "postgres")
PG_DATABASE = os.getenv("PG_DATABASE", "video_agent")

# 构建异步连接 URL（asyncpg 驱动）
PG_URL = f"postgresql+asyncpg://{PG_USER}:{PG_PASSWORD}@{PG_HOST}:{PG_PORT}/{PG_DATABASE}"

# 全局引擎和会话工厂
engine = None
async_session_factory: async_sessionmaker[AsyncSession] = None


class Base(DeclarativeBase):
    """ORM 模型基类"""
    pass


async def init_pg_engine():
    """
    初始化 PostgreSQL 异步引擎和会话工厂。
    在应用启动时调用一次。
    """
    global engine, async_session_factory

    # 创建异步引擎
    engine = create_async_engine(
        PG_URL,
        echo=False,  # 生产环境关闭 SQL 日志
        pool_size=5,
        max_overflow=10,
        pool_pre_ping=True,  # 连接池健康检查
    )

    # 创建会话工厂
    async_session_factory = async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    print(f"✅ PostgreSQL 连接池已就绪: {PG_HOST}:{PG_PORT}/{PG_DATABASE}")


async def close_pg_engine():
    """
    关闭 PostgreSQL 连接池。
    在应用关闭时调用。
    """
    global engine
    if engine:
        await engine.dispose()
        print("🛑 PostgreSQL 连接池已关闭")


async def get_session() -> AsyncSession:
    """
    获取数据库会话（依赖注入用）。

    使用方式：
        async with get_session() as session:
            # 执行数据库操作
            await session.commit()

    或作为 FastAPI 依赖：
        @router.get("/xxx")
        async def xxx(session: AsyncSession = Depends(get_session)):
            ...
    """
    if async_session_factory is None:
        raise RuntimeError("PostgreSQL 未初始化，请先调用 init_pg_engine()")

    async with async_session_factory() as session:
        yield session