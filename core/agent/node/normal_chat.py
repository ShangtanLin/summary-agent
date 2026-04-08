"""
普通对话节点：处理简单的打招呼、日常对话等无需复杂规划的请求。

当 Intent 识别为 [CHITCHAT] 时，直接走此节点回复用户，无需经过 Planner/Worker 流程。
"""

from langchain_core.messages import AIMessage
from langchain_core.prompts import ChatPromptTemplate
from langgraph.types import Command
from langgraph.graph import END
from core.agent.model import model
from core.agent.state import AgentState
from core.agent.node.intent import trimmer  # 复用 intent 的 trimmer（最近10条消息）
import config.cancel_config as cancel_config


# ========== 普通对话 Prompt ==========
NORMAL_CHAT_SYSTEM_PROMPT = """你是一个友好、亲切的 B 站视频助手。

当用户和你打招呼或闲聊时，请用温暖的方式回应。

你可以：
- 简单介绍自己是 B 站视频助手
- 告诉用户你能帮助他做什么（搜索视频、总结内容、查看收藏夹等）
- 用轻松的语气和用户对话

回复要求：
- 简短、友好、不要过长
- 可以适当引导用户使用你的功能
"""


# ========== 普通对话节点 ==========
async def normal_chat_node(state: AgentState):
    """
    普通对话节点：直接回复用户，无需规划流程。

    输出：
        Command(goto=END) - 回复完成后直接结束
    """
    print("\n--- 💬 Normal Chat 处理普通对话 ---")

    # ========== 0. 取消检查 ==========
    thread_id = state.get("thread_id", "")
    if cancel_config.is_cancelled(thread_id):
        print(f"--- ⏹️ Normal Chat 检测到取消信号，终止流程 ---")
        # 不返回中断消息，由 event_generator 统一处理保存
        return Command(goto=END)

    # 进度信号：节点开始
    progress_messages = [AIMessage(content="RUNNING_NODE:normal_chat:正在思考回复...")]

    # 过滤掉进度信号，只保留有效对话内容
    filtered_messages = []
    for msg in state.get("messages", []):
        content = msg.content if hasattr(msg, "content") else str(msg)
        # 跳过进度信号类消息
        if content.startswith(("RUNNING_", "COMPLETED_", "ERROR_", "[PLAN]:", "[THREAD_ID]:")):
            continue
        filtered_messages.append(msg)

    # 使用 trimmer 限制为最近10条消息
    trimmed_messages = trimmer.invoke(filtered_messages)

    # 构建处理链（只用 prompt + model，不用 StrOutputParser，方便收集流式 chunk）
    prompt = ChatPromptTemplate.from_messages([
        ("system", NORMAL_CHAT_SYSTEM_PROMPT),
        ("placeholder", "{messages}")
    ])

    # 使用流式调用，边生成边收集，支持中断时保存部分内容
    response_chunks = []
    try:
        # 构造输入
        prompt_messages = prompt.format_messages(messages=trimmed_messages)

        async for chunk in model.astream(prompt_messages, {"tags": ["normal_chat"]}):
            # 收集每个 chunk 的内容
            if hasattr(chunk, 'content'):
                response_chunks.append(chunk.content)

            # 每次循环检查取消标志
            if cancel_config.is_cancelled(thread_id):
                print(f"--- ⏹️ Normal Chat 生成中被中断，保存已生成内容 ---")
                cancel_config.mark_response_saved(thread_id)
                partial_content = "".join(response_chunks)
                if partial_content:
                    return Command(
                        goto=END,
                        update={"messages": [AIMessage(content=partial_content)]}
                    )
                else:
                    return Command(goto=END)

        # 正常完成
        full_content = "".join(response_chunks)
        print(f"--- ✅ 回复生成完成 ---")

        # 进度信号：节点结束
        progress_messages.append(AIMessage(content="COMPLETED_NODE:normal_chat:回复完成"))

        # 返回回复并结束流程
        return Command(
            goto=END,
            update={
                "messages": progress_messages + [AIMessage(content=full_content)]
            }
        )

    except Exception as e:
        print(f"--- ❌ 对话回复失败: {e} ---")
        # 异常时检查是否已有部分内容
        partial_content = "".join(response_chunks)
        if partial_content and cancel_config.is_cancelled(thread_id):
            cancel_config.mark_response_saved(thread_id)
            return Command(
                goto=END,
                update={"messages": [AIMessage(content=partial_content)]}
            )

        # 进度信号：节点异常结束
        progress_messages.append(AIMessage(content="COMPLETED_NODE:normal_chat:回复失败，使用默认回复"))

        # 异常时返回默认回复
        return Command(
            goto=END,
            update={
                "messages": progress_messages + [AIMessage(content="你好！我是 B 站视频助手，可以帮你搜索视频、总结内容或查看收藏夹。有什么需要帮忙的吗？")]
            }
        )