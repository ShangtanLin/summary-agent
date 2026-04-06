from typing import Annotated, TypedDict, List, Union
from langgraph.graph.message import add_messages


# 定义一个简单的覆盖函数，确保 index 总是取最新的值
def update_index(left: int, right: int) -> int:
    return right

# 类名随便取，TypedDict是约束好了的
class AgentState(TypedDict):


    # langgarph自动实现的消息追加
    # ========== 1. 基础对话 ==========
    # add_messages 确保对话历史不断追加，不会互相覆盖
    messages: Annotated[list, add_messages] #Annotated是约束好了的
    user_id: str
    thread_id: str  # 会话ID，用于取消生成时检查标志

    # ========== 2. 意图识别 ==========
    # 存储 Intent 节点识别出的意图标签，用于路由决策
    current_intent: str

    # ========== 3. 任务规划 ==========
    # plan 由 Planner 一次性生成，后续 Worker 按索引逐项执行
    plan: List[str]

    # 进度索引：记录 Worker 当前执行到第几步
    current_step_index: Annotated[int, update_index]

    # ========== 4. 中间数据存储 ==========
    # Worker 每一步产生的原始数据（如抓取的 JSON）都会追加存储
    # 方便最后 [RESPOND] 步骤一次性读取所有”劳动成果”
    intermediate_steps: Annotated[list, add_messages]

    # ========== 5. 业务上下文 ==========
    long_term_memory: str
    video_context: List[dict]
