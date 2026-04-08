# schemas/conversation.py
"""
会话相关请求/响应模型。
"""

from pydantic import BaseModel, Field


class UpdateTitleRequest(BaseModel):
    """更新会话标题请求"""
    title: str = Field(..., description="会话标题", min_length=1, max_length=256)