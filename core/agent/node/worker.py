"""
Worker 执行节点：使用 MCP 工具自主完成任务。

改动：
    - 引入 MCP Client，让 LLM 决策调用哪个 MCP 工具
    - 去掉硬编码的工具调用逻辑
"""

import json
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.types import Command
from langgraph.graph import END
from core.agent.state import AgentState
from core.agent.model import model
from core.agent.mcp.mcp_client import mcp_client_session, get_mcp_tools, call_mcp_tool
import config.cancel_config as cancel_config


async def worker_node(state: AgentState):
    """
    Worker 执行节点：按 Planner 生成的任务清单逐项执行。

    使用 MCP 工具：
        - 需要工具调用的任务：让 LLM 决策使用哪个 MCP 工具
        - RESPOND 任务：生成最终回复
    """

    # ========== 0. 取消检查 ==========
    thread_id = state.get("thread_id", "")
    if cancel_config.is_cancelled(thread_id):
        print(f"--- ⏹️ Worker 检测到取消信号，终止流程 ---")
        return Command(goto=END)

    # ========== 1. 状态读取 ==========
    plan = state.get("plan", [])
    idx = state.get("current_step_index", 0)

    print(f"--- 🛠️ Worker 开始执行 ---")
    print(f"--- 任务总数: {len(plan)}, 当前索引: {idx} ---")

    # ========== 2. 防御性检查 ==========
    if not plan:
        print("--- ❌ Plan 为空，无法执行，终止流程 ---")
        return Command(
            goto=END,
            update={"messages": [AIMessage(content="规划异常，请重新描述您的需求。")]}
        )

    if idx >= len(plan):
        print(f"--- ✅ 所有任务已完成 (索引 {idx} >= 任务数 {len(plan)}) ---")
        return Command(goto=END)

    # ========== 3. 执行当前任务 ==========
    current_step = plan[idx]
    print(f"--- 🎯 正在执行第 {idx + 1} 步: {current_step} ---")

    new_messages = []
    new_intermediate_data = []

    # 仅在第一次进入时发送节点级开始信号
    if idx == 0:
        new_messages.append(AIMessage(content="RUNNING_NODE:worker:开始执行任务清单"))

    # ========== 4. 判断任务类型 ==========

    # --- 任务类型 A: 总结对话 ---
    if "[SUMMARY_CHAT]" in current_step:
        if cancel_config.is_cancelled(thread_id):
            print(f"--- ⏹️ SUMMARY_CHAT 前检测到取消信号 ---")
            return Command(goto=END)

        new_messages.append(AIMessage(content=f"RUNNING_STEP:{idx}:正在总结对话内容..."))

        # 格式化对话历史
        history_lines = []
        for msg in state.get("messages", []):
            msg_type = "用户" if msg.type == "human" else "助手"
            content = msg.content if hasattr(msg, "content") else str(msg)
            # 过滤掉进度信号等非对话内容
            if not content.startswith(("RUNNING_", "COMPLETED_", "ERROR_", "[PLAN]:", "[THREAD_ID]:", "[CANCELLED]:", "[NEWLINE]")):
                history_lines.append(f"【{msg_type}】: {content}")

        history_text = "\n".join(history_lines)

        summary_prompt = f"""请对以下对话内容进行简洁的总结，提炼关键信息：

{history_text}

总结要求：
1. 突出用户的核心需求
2. 概括已讨论的主要内容
3. 如有未解决的问题，请指出
4. 控制在200字以内
"""

        # 流式生成总结
        response_chunks = []
        try:
            async for chunk in model.astream([HumanMessage(content=summary_prompt)], {"tags": ["worker"]}):
                if hasattr(chunk, 'content'):
                    response_chunks.append(chunk.content)

                if cancel_config.is_cancelled(thread_id):
                    print(f"--- ⏹️ SUMMARY_CHAT 生成中被中断 ---")
                    partial_content = "".join(response_chunks)
                    if partial_content:
                        return Command(
                            goto=END,
                            update={"messages": [AIMessage(content=partial_content)]}
                        )
                    else:
                        return Command(goto=END)

            full_content = "".join(response_chunks)
            new_messages.append(AIMessage(content=f"COMPLETED_STEP:{idx}:总结完成"))
            new_intermediate_data.append(AIMessage(content=full_content))

        except Exception as e:
            print(f"--- ❌ SUMMARY_CHAT 生成异常: {e} ---")
            new_messages.append(AIMessage(content=f"ERROR_STEP:{idx}:总结生成失败: {str(e)}"))

    # --- 任务类型 B/C: 需要工具调用的任务 (FETCH_COLLECTION, SUMMARY 等) ---
    # 这些任务让 LLM 决策使用哪个 MCP 工具
    elif "[RESPOND]" not in current_step and "[SUMMARY_CHAT]" not in current_step:
        # 再次检查取消标志（耗时操作前）
        if cancel_config.is_cancelled(thread_id):
            print(f"--- ⏹️ 工具调用前检测到取消信号 ---")
            return Command(goto=END)

        # 发送执行开始信号
        new_messages.append(AIMessage(content=f"RUNNING_STEP:{idx}:正在执行: {current_step}"))

        try:
            # 连接 MCP Server，让 LLM 决策工具调用
            async with mcp_client_session() as session:
                # 获取 MCP 工具列表
                tools = await get_mcp_tools(session)

                # 绑定工具到 model
                model_with_tools = model.bind_tools(tools)

                # 构造任务提示：让 LLM 根据任务描述决策调用哪个工具
                task_prompt = HumanMessage(content=f"""请执行以下任务：
{current_step}

可用工具：
- get_bili_meta: 获取B站视频信息（需BV号）
- list_favorites: 获取B站收藏夹列表
- get_zhihu_hot: 获取知乎实时热榜
- zhihu_login: 启动知乎登录浏览器让用户扫码
- save_file: 保存文件到本地（需内容和路径）
- send_email: 发送邮件（需收件人、主题、正文）

请根据任务需求选择合适的工具执行。如果工具返回错误信息，请理解错误原因并采取相应措施。
""")

                # 循环调用工具，直到 LLM 认为任务完成
                tool_messages = [task_prompt]
                max_iterations = 5  # 防止无限循环

                for iteration in range(max_iterations):
                    # LLM 决策
                    response = await model_with_tools.ainvoke(tool_messages)

                    # 处理 tool_calls
                    if response.tool_calls:
                        print(f"--- 🔧 LLM 决策调用工具 (迭代 {iteration + 1}) ---")
                        tool_messages.append(response)

                        for tool_call in response.tool_calls:
                            func_name = tool_call["name"]
                            func_args = tool_call["args"]

                            print(f"调用: {func_name}, 参数: {func_args}")

                            # 通过 MCP Client 执行工具
                            result = await call_mcp_tool(session, func_name, func_args)
                            print(f"结果: {result[:300]}...")

                            # 存储工具结果
                            new_intermediate_data.append(AIMessage(content=result))

                            # 将工具结果加入消息历史
                            tool_messages.append(
                                ToolMessage(content=result, tool_call_id=tool_call["id"])
                            )

                            # ===== 特殊标记处理 =====
                            # 如果返回 [WAIT_LOGIN]，说明需要等待用户扫码，结束当前轮次
                            if "[WAIT_LOGIN]" in result:
                                print(f"--- ⏸️ 检测到 WAIT_LOGIN，等待用户扫码 ---")
                                new_messages.append(AIMessage(content=f"COMPLETED_STEP:{idx}:需要用户操作"))

                                # 固定的提示消息，让 LLM 流式输出
                                fixed_message = "检测到您还没登录知乎，需要先登录才能查看热榜哦~ 登录成功后请再次发送请求，我会继续为您获取数据。"
                                login_prompt = HumanMessage(content=f"请直接输出以下内容，不要添加任何额外内容：\n{fixed_message}")

                                # 流式输出（routes.py 会通过 on_chat_model_stream 推送给前端）
                                streamed_content = []
                                async for chunk in model.astream([login_prompt], {"tags": ["worker"]}):
                                    if hasattr(chunk, 'content') and chunk.content:
                                        streamed_content.append(chunk.content)

                                # 等待用户阅读流式消息
                                import asyncio
                                await asyncio.sleep(2)

                                # 返回确认请求（确认消息用 additional_kwargs 标记，routes.py 会特殊处理）
                                return Command(
                                    goto=END,
                                    update={
                                        "messages": new_messages + [
                                            AIMessage(content="".join(streamed_content)),
                                            # 确认消息用 empty_content 标记，不存入 Redis 历史记录
                                            AIMessage(content="[CONFIRM_MSG]:是否现在打开浏览器登录？", additional_kwargs={"confirm_action": "zhihu_login", "skip_history": True})
                                        ],
                                        "intermediate_steps": new_intermediate_data
                                    }
                                )

                    else:
                        # LLM 没有更多工具调用，工具执行阶段完成
                        # 不存储 LLM 的总结，让 [RESPOND] 步骤统一生成回复
                        print(f"--- ✅ 工具调用阶段完成 (迭代 {iteration + 1}) ---")
                        break

                new_messages.append(AIMessage(content=f"COMPLETED_STEP:{idx}:执行完成"))

        except Exception as e:
            print(f"--- ❌ 工具调用失败: {e} ---")
            new_messages.append(AIMessage(content=f"ERROR_STEP:{idx}:工具调用失败: {str(e)}"))

    # --- 任务类型 C: 生成最终回复 ---
    elif "[RESPOND]" in current_step:
        if cancel_config.is_cancelled(thread_id):
            print(f"--- ⏹️ RESPOND 前检测到取消信号 ---")
            return Command(goto=END)

        new_messages.append(AIMessage(content=f"RUNNING_STEP:{idx}:正在组织语言回复你..."))

        # 从 intermediate_steps 中提取之前步骤存入的所有数据
        all_data = ""
        if state.get("intermediate_steps"):
            all_data = "\n".join([m.content for m in state["intermediate_steps"]])

        # 补充本轮产生的中间数据（如果有）
        if new_intermediate_data:
            all_data += "\n" + "\n".join([m.content for m in new_intermediate_data])

        final_prompt = f"""你是一个专业的 B 站小助手。请根据以下抓取到的原始数据，回答用户的要求。
        原始数据: {all_data if all_data else "暂无数据"}
        用户原始问题: {state['messages'][0].content}
        请用亲切的语气，以列表形式展示。
        """

        # 使用流式调用，边生成边收集，支持中断时保存部分内容
        response_chunks = []
        try:
            if cancel_config.is_cancelled(thread_id):
                print(f"--- ⏹️ RESPOND 开始前检测到取消信号 ---")
                return Command(goto=END)

            async for chunk in model.astream([HumanMessage(content=final_prompt)], {"tags": ["worker"]}):
                if hasattr(chunk, 'content'):
                    response_chunks.append(chunk.content)

                if cancel_config.is_cancelled(thread_id):
                    print(f"--- ⏹️ RESPOND 生成中被中断，保存已生成内容 ---")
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
            response = AIMessage(content=full_content)

            if cancel_config.is_cancelled(thread_id):
                print(f"--- ⏹️ RESPOND 完成后检测到取消信号，保存已生成回复 ---")
                cancel_config.mark_response_saved(thread_id)
                return Command(
                    goto=END,
                    update={"messages": [response]}
                )

            new_messages.append(AIMessage(content=f"COMPLETED_STEP:{idx}:回复生成完毕"))
            new_messages.append(response)

        except Exception as e:
            print(f"--- ❌ RESPOND 生成异常: {e} ---")
            partial_content = "".join(response_chunks)
            if partial_content and cancel_config.is_cancelled(thread_id):
                cancel_config.mark_response_saved(thread_id)
                return Command(
                    goto=END,
                    update={"messages": [AIMessage(content=partial_content)]}
                )
            return Command(
                goto=END,
                update={"messages": [AIMessage(content=f"回复生成失败: {str(e)}")]}
            )

    # ========== 5. 判断下一步去向 ==========
    next_idx = idx + 1

    if next_idx >= len(plan):
        print(f"--- ✅ 任务全部完成，流程结束 ---")
        new_messages.append(AIMessage(content="COMPLETED_NODE:worker:执行完成"))
        return Command(
            goto=END,
            update={
                "messages": new_messages,
                "intermediate_steps": new_intermediate_data
            }
        )
    else:
        print(f"--- 🔄 当前任务完成，准备执行第 {next_idx + 1} 步 ---")
        return Command(
            goto="worker",
            update={
                "messages": new_messages,
                "intermediate_steps": new_intermediate_data,
                "current_step_index": next_idx
            }
        )