# models/conversation.py
"""
对话记录 ORM 模型。

映射 PostgreSQL 表结构，用于长期持久化存储。
"""

from datetime import datetime
from typing import Optional, List
from enum import Enum
from sqlalchemy import String, Text, Integer, ForeignKey, Index, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import JSONB, ENUM

from config.pg_config import Base


# ==================== 枚举类型 ====================
class MessageRole(str, Enum):
    """消息角色"""
    HUMAN = "human"
    AI = "ai"
    SYSTEM = "system"


class ConversationStatus(str, Enum):
    """会话状态"""
    ACTIVE = "active"
    DELETED = "deleted"


# PostgreSQL 枚举类型（用于数据库映射）
message_role_enum = ENUM(
    "human", "ai", "system",
    name="message_role",
    create_type=False
)

conversation_status_enum = ENUM(
    "active", "deleted",
    name="conversation_status",
    create_type=False
)


# ==================== 会话表 ====================
class Conversation(Base):
    """会话表 - 存储 thread 级别信息"""
    __tablename__ = "conversations"

    # thread_id 作为主键（唯一标识）
    thread_id: Mapped[str] = mapped_column(String(64), primary_key=True, nullable=False)
    user_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)

    # 会话状态
    title: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    status: Mapped[ConversationStatus] = mapped_column(
        conversation_status_enum,
        nullable=False,
        default=ConversationStatus.ACTIVE
    )

    # 任务执行信息
    plan: Mapped[Optional[List[str]]] = mapped_column(JSONB, nullable=True)
    current_step_index: Mapped[int] = mapped_column(Integer, default=0)

    # 上下文数据
    long_term_memory: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    intermediate_steps: Mapped[Optional[List[dict]]] = mapped_column(JSONB, nullable=True)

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

    # 关联消息（一对多）
    messages: Mapped[List["Message"]] = relationship(
        "Message",
        back_populates="conversation",
        cascade="all, delete-orphan",
        lazy="selectin"
    )

    def __repr__(self) -> str:
        return f"<Conversation(thread_id={self.thread_id}, user_id={self.user_id})>"


# ==================== 消息表 ====================
class Message(Base):
    """消息表 - 存储每条对话消息"""
    __tablename__ = "messages"

    # 主键
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # 关联字段：thread_id 作为外键，直接关联 conversations.thread_id
    thread_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("conversations.thread_id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    # 消息内容
    role: Mapped[MessageRole] = mapped_column(message_role_enum, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)

    # 元数据
    extra_metadata: Mapped[Optional[dict]] = mapped_column("metadata", JSONB, nullable=True)

    # 时间戳
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), nullable=False)

    # 关联会话
    conversation: Mapped[Optional["Conversation"]] = relationship(
        "Conversation",
        back_populates="messages"
    )

    def __repr__(self) -> str:
        return f"<Message(id={self.id}, thread_id={self.thread_id}, role={self.role})>"