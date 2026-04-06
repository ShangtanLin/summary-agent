"""
取消标志管理模块。

用于实现停止生成功能，存储每个会话的取消状态。
"""

# 取消标志存储：thread_id -> bool
cancel_flags: dict[str, bool] = {}

# 已保存回复标志：thread_id -> bool（表示节点已保存了 LLM 回复）
response_saved: dict[str, bool] = {}


def set_cancel(thread_id: str):
    """设置指定会话的取消标志。"""
    cancel_flags[thread_id] = True


def is_cancelled(thread_id: str) -> bool:
    """检查指定会话是否已取消。"""
    return cancel_flags.get(thread_id, False)


def clear_cancel(thread_id: str):
    """清除指定会话的取消标志。"""
    cancel_flags[thread_id] = False


def mark_response_saved(thread_id: str):
    """标记已保存 LLM 回复。"""
    response_saved[thread_id] = True


def has_response_saved(thread_id: str) -> bool:
    """检查是否已保存 LLM 回复。"""
    return response_saved.get(thread_id, False)


def clear_response_saved(thread_id: str):
    """清除已保存回复标志。"""
    response_saved[thread_id] = False