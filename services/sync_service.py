# services/sync_service.py
"""
Redis → PostgreSQL 同步服务。

将 LangGraph checkpointer 中的对话状态同步到 PostgreSQL 长期存储。
"""

from typing import Optional, List, Dict, Any
from datetime import datetime
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, BaseMessage

from config import pg_config  # 导入模块而非变量
from models.conversation import (
    Conversation,
    Message,
    MessageRole,
    ConversationStatus
)


class SyncService:
    """
    对话记录同步服务。

    负责将 Redis 中的临时状态持久化到 PostgreSQL。

    使用方式：
        # 实时同步（对话结束时调用）
        await sync_service.sync_from_state(thread_id, state_dict)

        # 批量同步历史数据
        await sync_service.sync_batch(thread_ids)
    """

    async def sync_from_state(
        self,
        thread_id: str,
        user_id: str,
        state: Dict[str, Any]
    ) -> Optional[Conversation]:
        """
        从 AgentState 同步到 PostgreSQL。

        Args:
            thread_id: 会话唯一标识
            user_id: 用户标识
            state: LangGraph AgentState 字典

        Returns:
            同步后的 Conversation 对象
        """
        if pg_config.async_session_factory is None:
            raise RuntimeError("PostgreSQL 未初始化，请先调用 init_pg_engine()")

        async with pg_config.async_session_factory() as session:
            # 1. 查询是否已存在该会话
            result = await session.execute(
                select(Conversation).where(Conversation.thread_id == thread_id)
            )
            existing_conversation = result.scalar_one_or_none()

            # 2. 提取状态数据
            plan = state.get("plan", [])
            current_step_index = state.get("current_step_index", 0)
            long_term_memory = state.get("long_term_memory", "")
            intermediate_steps = self._parse_intermediate_steps(state.get("intermediate_steps", []))
            messages = state.get("messages", [])

            # 3. 生成会话标题（从第一条用户消息提取）
            title = self._extract_title(messages)

            if existing_conversation:
                # 更新已有会话
                existing_conversation.user_id = user_id
                existing_conversation.title = title or existing_conversation.title
                existing_conversation.plan = plan
                existing_conversation.current_step_index = current_step_index
                existing_conversation.long_term_memory = long_term_memory
                existing_conversation.intermediate_steps = intermediate_steps
                existing_conversation.updated_at = datetime.now()

                conversation = existing_conversation
            else:
                # 创建新会话
                conversation = Conversation(
                    thread_id=thread_id,
                    user_id=user_id,
                    title=title,
                    status=ConversationStatus.ACTIVE,
                    plan=plan,
                    current_step_index=current_step_index,
                    long_term_memory=long_term_memory,
                    intermediate_steps=intermediate_steps
                )
                session.add(conversation)

            # 同步消息（增量同步）
            await self._sync_messages(session, conversation, messages)

            await session.commit()
            return conversation

    async def _sync_messages(
        self,
        session: AsyncSession,
        conversation: Conversation,
        messages: List[BaseMessage]
    ) -> None:
        """
        增量同步消息列表。

        只同步新增的消息，避免重复插入。
        """
        # 查询已存在的消息数量
        result = await session.execute(
            select(Message.id).where(Message.thread_id == conversation.thread_id).order_by(Message.id)
        )
        existing_ids = [row[0] for row in result.fetchall()]
        existing_count = len(existing_ids)

        # 只处理新增的消息
        new_messages = messages[existing_count:]

        for idx, msg in enumerate(new_messages):
            # 转换消息角色
            role = self._parse_message_role(msg)
            if role is None:
                continue  # 跳过不支持的消息类型

            # 提取元数据
            msg_metadata = None
            if hasattr(msg, "additional_kwargs") and msg.additional_kwargs:
                msg_metadata = dict(msg.additional_kwargs)

            # 过滤掉不需要保存的消息（如进度信号）
            content = msg.content if hasattr(msg, "content") else str(msg)
            if self._should_skip_message(content, msg_metadata):
                continue

            message_obj = Message(
                thread_id=conversation.thread_id,
                role=role,
                content=content,
                extra_metadata=msg_metadata
            )
            session.add(message_obj)

    def _parse_message_role(self, msg: BaseMessage) -> Optional[MessageRole]:
        """解析消息类型为角色枚举"""
        if isinstance(msg, HumanMessage):
            return MessageRole.HUMAN
        elif isinstance(msg, AIMessage):
            return MessageRole.AI
        elif isinstance(msg, SystemMessage):
            return MessageRole.SYSTEM
        # 处理其他消息类型
        msg_type = getattr(msg, "type", None)
        if msg_type == "human":
            return MessageRole.HUMAN
        elif msg_type == "ai":
            return MessageRole.AI
        elif msg_type == "system":
            return MessageRole.SYSTEM
        return None

    def _extract_title(self, messages: List[BaseMessage]) -> Optional[str]:
        """从第一条用户消息提取会话标题"""
        for msg in messages:
            if isinstance(msg, HumanMessage) or getattr(msg, "type", None) == "human":
                content = msg.content if hasattr(msg, "content") else str(msg)
                # 截取前50字符作为标题
                if content:
                    return content[:50] + "..." if len(content) > 50 else content
        return None

    def _parse_intermediate_steps(self, steps: List[Any]) -> Optional[List[dict]]:
        """解析中间步骤为可存储格式"""
        if not steps:
            return None
        result = []
        for step in steps:
            if isinstance(step, dict):
                result.append(step)
            elif hasattr(step, "content"):
                result.append({"content": step.content})
            else:
                result.append({"raw": str(step)})
        return result

    def _should_skip_message(self, content: str, metadata: Optional[dict]) -> bool:
        """判断是否跳过该消息（不保存到数据库）"""
        # 跳过进度信号消息（与 Redis 修剪逻辑保持一致）
        if content.startswith((
            "RUNNING_", "COMPLETED_", "ERROR_",
            "[PLAN]:", "[THREAD_ID]:", "[CONFIRM_MSG]:",
            "[CANCELLED]:", "[NEWLINE]"
        )):
            return True
        # 跳过标记为 skip_history 的消息
        if metadata and metadata.get("skip_history"):
            return True
        return False

    async def get_conversation(self, thread_id: str) -> Optional[Conversation]:
        """查询会话记录"""
        async with pg_config.async_session_factory() as session:
            result = await session.execute(
                select(Conversation).where(Conversation.thread_id == thread_id)
            )
            return result.scalar_one_or_none()

    async def get_user_conversations(
        self,
        user_id: str,
        limit: int = 20,
        offset: int = 0,
        status: ConversationStatus = ConversationStatus.ACTIVE
    ) -> List[Conversation]:
        """查询用户的会话列表"""
        async with pg_config.async_session_factory() as session:
            result = await session.execute(
                select(Conversation)
                .where(Conversation.user_id == user_id)
                .where(Conversation.status == status)
                .order_by(Conversation.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
            return result.scalars().all()

    async def get_messages(self, thread_id: str) -> List[Message]:
        """查询会话的所有消息"""
        async with pg_config.async_session_factory() as session:
            result = await session.execute(
                select(Message)
                .where(Message.thread_id == thread_id)
                .order_by(Message.created_at.asc())
            )
            return result.scalars().all()

    async def delete_conversation(self, thread_id: str) -> bool:
        """删除会话（软删除）"""
        async with pg_config.async_session_factory() as session:
            result = await session.execute(
                update(Conversation)
                .where(Conversation.thread_id == thread_id)
                .values(status=ConversationStatus.DELETED)
            )
            await session.commit()
            return result.rowcount > 0

    async def update_title(self, thread_id: str, title: str) -> bool:
        """更新会话标题"""
        async with pg_config.async_session_factory() as session:
            result = await session.execute(
                update(Conversation)
                .where(Conversation.thread_id == thread_id)
                .values(title=title)
            )
            await session.commit()
            return result.rowcount > 0


# 全局单例
sync_service = SyncService()