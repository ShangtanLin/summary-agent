"""
MCP Client：连接 MCP Server，获取工具列表，供 LangChain model 使用。

职责：
    1. 启动并连接 MCP Server
    2. 发现工具列表
    3. 执行工具调用（当 LLM 决策调用时）
"""

import asyncio
import json
import sys
from pathlib import Path
from contextlib import asynccontextmanager
from typing import List, Dict, Any

# 确保能找到项目根目录的模块
_project_root = Path(__file__).parent.parent.parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from core.agent.model import model


@asynccontextmanager
async def mcp_client_session(server_script_path: str = "core/agent/mcp/mcp_server.py"):
    """
    MCP Client 上下文管理器：管理 Server 连接生命周期

    用法：
        async with mcp_client_session() as session:
            tools = await get_mcp_tools(session)
            result = await call_mcp_tool(session, "get_bili_meta", {"bv_id": "BV123"})
    """
    server_params = StdioServerParameters(
        command="python",
        args=[server_script_path],
    )

    # 正确使用 async with 管理整个生命周期
    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            print("--- MCP Client 已连接 Server ---")
            yield session
            print("--- MCP Client 已断开 ---")


async def get_mcp_tools(session: ClientSession) -> List[Dict]:
    """
    获取 MCP Server 提供的工具列表，并转换为 LangChain 格式

    Args:
        session: MCP ClientSession 实例

    Returns:
        LangChain 兼容的工具列表
    """
    tools_resp = await session.list_tools()

    langchain_tools = []
    for tool in tools_resp.tools:
        langchain_tools.append({
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.inputSchema
            }
        })

    print(f"--- 已发现 MCP 工具: {[t['function']['name'] for t in langchain_tools]} ---")
    return langchain_tools


async def call_mcp_tool(session: ClientSession, name: str, arguments: Dict[str, Any]) -> str:
    """
    执行 MCP 工具调用

    Args:
        session: MCP ClientSession 实例
        name: 工具名称
        arguments: 工具参数

    Returns:
        工具执行结果
    """
    result = await session.call_tool(name, arguments)

    # 提取结果内容
    if result.content:
        # result.content 可能是列表，需要拼接
        if isinstance(result.content, list):
            return "\n".join([
                item.text if hasattr(item, 'text') else str(item)
                for item in result.content
            ])
        return str(result.content)

    return "工具执行完成，无返回内容"


# ========== 演示：完整流程 ==========

async def demo_mcp_flow():
    """
    演示 MCP + LangChain model 的完整流程：
        1. 连接 MCP Server
        2. 获取工具列表
        3. 绑定工具到 model
        4. LLM 决策调用
        5. MCP Client 执行工具
        6. LLM 生成最终回答
    """
    from langchain_core.messages import HumanMessage, ToolMessage

    # 1. 连接 MCP Server（使用上下文管理器）
    async with mcp_client_session() as session:
        # 2. 获取工具列表
        tools = await get_mcp_tools(session)

        # 3. 绑定工具到 model（创建带工具能力的副本）
        model_with_tools = model.bind_tools(tools)

        # 4. 用户问题
        messages = [
            HumanMessage(content="帮我看看收藏夹 folder_123 里面都有什么，并总结一下 BV123 这个视频。")
        ]

        print("\n--- 用户问题 ---")
        print(messages[0].content)

        # 5. 第一次调用：LLM 决策是否需要工具
        response = await model_with_tools.ainvoke(messages)

        # 6. 处理 tool_calls
        if response.tool_calls:
            print("\n--- LLM 决策调用工具 ---")
            messages.append(response)  # 记录 LLM 的决策

            for tool_call in response.tool_calls:
                func_name = tool_call["name"]
                func_args = tool_call["args"]

                print(f"调用: {func_name}, 参数: {func_args}")

                # 7. 通过 MCP Client 执行工具
                result = await call_mcp_tool(session, func_name, func_args)
                print(f"结果: {result}")

                # 8. 将工具结果加入消息历史
                messages.append(
                    ToolMessage(content=result, tool_call_id=tool_call["id"])
                )

            # 9. 第二次调用：LLM 根据工具结果生成最终回答
            print("\n--- LLM 生成最终回答 ---")
            final_response = await model.ainvoke(messages)  # 这次不需要工具
            print(final_response.content)

        else:
            # LLM 认为不需要工具，直接回答
            print("\n--- LLM 直接回答 ---")
            print(response.content)


if __name__ == "__main__":
    # 运行演示
    asyncio.run(demo_mcp_flow())