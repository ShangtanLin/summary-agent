"""
意图识别节点：分析用户输入，决定后续流程走向。

流程分流逻辑：
    - [VIDEO_SEARCH] / [VIDEO_SUMMARY] → 需要规划 → goto="planner"
    - [NORMAL_CHAT] → 简单闲聊 → goto="normal_chat" (直接回复，无需规划)
"""

from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.messages import trim_messages, AIMessage
from langgraph.types import Command
from langgraph.graph import END
from core.agent.model import model
from core.agent.state import AgentState


# ========== 1. 消息修剪器 ==========
# 防止历史记录过长，只保留最近 10 条消息
# 使用 len 函数计数，不依赖模型的 token 计算（qwen 不支持）
MAX_MESSAGES = 10  # 消息数量上限

trimmer = trim_messages(
    max_tokens=MAX_MESSAGES,  # 注：参数名是库函数定义的，实际限制的是消息数量
    strategy="last",
    token_counter=len,  # 用 len 函数计算消息数量
    include_system=True,
)


# ========== 2. 意图识别关键词规则 ==========
# 关键词匹配规则（优先级高于 LLM，响应更快）
INTENT_KEYWORDS = {
    "[NORMAL_CHAT]": ["你好", "您好", "嗨", "哈喽", "你是谁", "你是", "名字", "谢谢", "感谢", "再见", "拜拜", "怎么样", "如何"],
    "[VIDEO_SEARCH]": ["帮我找", "搜索", "查找", "找视频", "有什么视频", "推荐视频", "看看", "有哪些"],
    "[VIDEO_SUMMARY]": ["总结", "摘要", "概括", "这个视频", "BV", "bv", "讲了什么", "说什么"],
    "[CHAT_SUMMARY]": ["总结对话", "总结我们的对话", "回顾一下", "我们聊了什么", "刚才聊了", "总结一下刚才", "聊天总结"],
}

# LLM 备用 Prompt（仅当关键词匹配失败时使用）
INTENT_SYSTEM_PROMPT = """你是意图分类器。请结合对话历史和用户当前输入，判断用户的真实意图。

输出标签：
- [VIDEO_SEARCH]: 搜索/找视频相关
- [VIDEO_SUMMARY]: 总结视频内容相关
- [ZHIHU_HOT]: 获取知乎热榜相关
- [CHAT_SUMMARY]: 总结对话历史/回顾聊天内容
- [NORMAL_CHAT]: 简单闲聊/打招呼/与上述功能无关的对话

仅输出标签，无其他文字。"""


# ========== 3. 意图识别节点 ==========
async def intent_node(state: AgentState):
    """
    意图识别节点：分析用户输入，返回 Command 决定下一步去向。

    优化策略：
    1. 优先使用关键词匹配（毫秒级响应）
    2. 匹配失败时调用 LLM（秒级响应）
    """
    print("\n--- 🧠 Intent 启动意图识别 ---")

    # 进度信号：节点开始
    progress_messages = [AIMessage(content="RUNNING_NODE:intent:正在识别意图...")]

    # 获取用户最新消息
    user_message = ""
    if state.get("messages"):
        last_msg = state["messages"][-1]
        user_message = last_msg.content if hasattr(last_msg, "content") else str(last_msg)

    # A. 优先使用关键词匹配
    intent = None
    for intent_label, keywords in INTENT_KEYWORDS.items():
        if any(kw in user_message for kw in keywords):
            intent = intent_label
            print(f"--- ⚡ 关键词匹配命中: {intent} ---")
            break

    # B. 关键词匹配失败，调用 LLM
    if intent is None:
        print("--- 🤖 关键词未命中，调用 LLM ---")

        # 过滤掉进度信号，只保留有效对话内容
        filtered_messages = []
        for msg in state.get("messages", []):
            content = msg.content if hasattr(msg, "content") else str(msg)
            # 跳过进度信号类消息
            if content.startswith(("RUNNING_", "COMPLETED_", "ERROR_", "[PLAN]:", "[THREAD_ID]:", "[CONFIRM_MSG]:")):
                continue
            filtered_messages.append(msg)

        # 使用 trimmer 限制为最近10条消息
        trimmed_messages = trimmer.invoke(filtered_messages)

        prompt = ChatPromptTemplate.from_messages([
            ("system", INTENT_SYSTEM_PROMPT),
            ("placeholder", "{messages}")
        ])

        chain = prompt | model | StrOutputParser()

        try:
            intent = await chain.ainvoke({"messages": trimmed_messages}, {"tags": ["intent"]})
            intent = intent.strip()
        except Exception as e:
            print(f"--- ❌ LLM 意图识别失败: {e} ---")
            intent = "[NORMAL_CHAT]"

    print(f"--- 🎯 识别结果: {intent} ---")

    # 进度信号：节点结束
    progress_messages.append(AIMessage(content=f"COMPLETED_NODE:intent:识别完成"))

    # C. 根据意图分流
    if intent in ["[VIDEO_SEARCH]", "[VIDEO_SUMMARY]", "[ZHIHU_HOT]", "[CHAT_SUMMARY]"]:
        print(f"--- ➡️ 分流至 Planner ---")
        return Command(
            goto="planner",
            update={"messages": progress_messages, "current_intent": intent}
        )
    else:
        print(f"--- ➡️ 分流至 Normal_Chat ---")
        return Command(
            goto="normal_chat",
            update={"messages": progress_messages, "current_intent": "[NORMAL_CHAT]"}
        )