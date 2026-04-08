import json
import re
from langchain_core.messages import AIMessage
from langchain_core.prompts import ChatPromptTemplate
from core.agent.model import model
from core.agent.state import AgentState

PLANNER_SYSTEM_PROMPT = """你是一个多平台内容助手（支持B站和知乎）的规划专家。
将用户需求拆解为具体执行步骤。

可选能力标签：
1. [FETCH_COLLECTION]: 获取B站收藏夹
2. [SEARCH]: 搜索B站视频
3. [SUMMARY]: 总结视频内容
4. [ZHIHU_HOT]: 获取知乎热榜
5. [SUMMARY_CHAT]: 总结对话历史
6. [SAVE_FILE]: 保存文件到本地
7. [SEND_EMAIL]: 发送邮件
8. [RESPOND]: 回复用户

输出要求：
- 纯JSON数组，如 ["[标签]: 参数"]
- 每个任务清单必须以 [RESPOND] 结尾
- 不要输出任何解释文字

示例：
"知乎热榜有哪些" → ["[ZHIHU_HOT]: 获取知乎热榜", "[RESPOND]: 回复用户"]
"保存到桌面" → ["[SAVE_FILE]: 保存文件", "[RESPOND]: 回复用户"]
"""

async def planner_node(state: AgentState):
    print("\n--- 📝 Planner 开始规划 ---")

    # 进度信号：节点开始
    progress_messages = [AIMessage(content="RUNNING_NODE:planner:正在规划任务...")]

    # 只取用户当前消息，不传入历史上下文
    user_message = state["messages"][-1].content if state.get("messages") else ""

    prompt = ChatPromptTemplate.from_messages([
        ("system", PLANNER_SYSTEM_PROMPT),
        ("human", "{user_message}")
    ])

    chain = prompt | model
    response = await chain.ainvoke({"user_message": user_message}, {"tags": ["planner"]})
    content = response.content.strip()

    # --- 1. 强化 JSON 提取逻辑 ---
    plan_list = []
    try:
        # 使用正则提取最外层的 [ ... ]，防止模型输出前后的废话
        match = re.search(r'(\[.*\])', content, re.DOTALL)
        if match:
            clean_content = match.group(1)
            plan_list = json.loads(clean_content)
        else:
            # 如果正则没抓到，尝试暴力清理
            clean_content = content.replace("```json", "").replace("```", "").strip()
            plan_list = json.loads(clean_content)
    except Exception as e:
        print(f"--- ❌ Planner 解析 JSON 失败: {e} ---")
        plan_list = ["[RESPOND]: 抱歉，我无法理解这个复杂的规划，请尝试更简单的描述。"]

    # --- 2. 兜底检查：确保 plan_list 是 List 且不为空 ---
    if not isinstance(plan_list, list) or len(plan_list) == 0:
        plan_list = ["[RESPOND]: 规划逻辑出现异常，请稍后再试。"]

    print(f"--- ✅ 最终任务清单: {plan_list} ---")

    # --- 3. 构造信号消息 (用于前端 TaskProgressPanel) ---
    # 我们把 plan 封装进 AIMessage，routes.py 会截获它并转成 SSE 推送给前端

    # 先添加完成信号
    progress_messages.append(AIMessage(content="COMPLETED_NODE:planner:规划完成"))

    # plan_signal是一个python对象，内容是一个带【plan】前缀的字符串
    plan_signal = AIMessage(content=f"[PLAN]:{json.dumps(plan_list, ensure_ascii=False)}")

    # 将 plan_signal 也加入 progress_messages
    progress_messages.append(plan_signal)

    # 节点之间的连接 1.动态跳转（command函数）    2.默认连接（图中有预定义边）
    # --- 4. 返回状态 ---
    return {
        "messages": progress_messages,   # 信号存入对话历史
        "plan": plan_list,            # 关键：持久化到 State
        "current_step_index": 0       # 关键：初始化索引
    }