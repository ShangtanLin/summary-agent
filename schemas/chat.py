# 消息协议

# schemas/chat.py
from pydantic import BaseModel, Field
from typing import Optional

class ChatRequest(BaseModel):
    query: str = Field(..., description="用户输入的聊天内容")
    user_id: str = Field(..., description="用户唯一标识，用于检索长期记忆")
    thread_id\
        : Optional[str] = Field(None, description="对话线程ID，用于维持短期记忆")