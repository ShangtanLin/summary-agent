"""
LangGraph 工作流定义：构建 AI Agent 的执行图结构。

流程说明：
    用户请求 → Intent (意图识别) → 分流决策
                                   ↓
        ┌─────────────────────────┼─────────────────────────┐
        │                         │                         │
        ↓                         ↓                         ↓
   [VIDEO_SEARCH]           [VIDEO_SUMMARY]            [CHITCHAT]
        │                         │                         │
        ↓                         ↓                         ↓
    Planner                   Planner                Normal_Chat
        │                         │                         │
        ↓                         ↓                         ↓
    Worker                    Worker                     END
   (自主循环)                (自主循环)

架构特点：
    所有节点使用 Command 机制自主决定下一步去向：
    - Intent: 根据识别结果分流到 Planner 或 Normal_Chat
    - Worker: 根据任务进度循环回自己或结束
"""

from langgraph.graph import StateGraph, END
from core.agent.state import AgentState
from core.agent.node.intent import intent_node
from core.agent.node.planner import planner_node
from core.agent.node.worker import worker_node
from core.agent.node.normal_chat import normal_chat_node


# ========== 构建图结构 ==========

workflow = StateGraph(AgentState)  # StateGraph是langgraph提供的类，用于创建有状态的图结构

# 1. 添加节点（工作单元）
workflow.add_node("intent", intent_node)            # 意图识别：分流决策
workflow.add_node("planner", planner_node)          # 规划节点：拆解任务清单
workflow.add_node("worker", worker_node)            # 执行节点：按清单逐项执行
workflow.add_node("normal_chat", normal_chat_node)  # 普通对话：直接回复简单对话

# 2. 设置入口点（用户请求从这里进入）
workflow.set_entry_point("intent")

# 3. 定义固定连线
# Intent → Planner / Normal_Chat 由 Intent 内部 Command 决定，无需定义边
# Planner → Worker：规划完成后交给 Worker 执行
workflow.add_edge("planner", "worker")

# Worker → 下一步由 Worker 内部 Command 决定：
#   - Command(goto="worker") → 继续执行下一任务
#   - Command(goto=END)      → 所有任务完成，结束流程

# ========== 导出 workflow 对象 ==========
# routes.py 会调用 workflow.compile() 编译成可执行的 Agent 应用