"""
测试 MCP send_email 工具
"""

import asyncio
import sys
import io
from pathlib import Path

# 设置 Windows 终端编码
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

_project_root = Path(__file__).parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from core.agent.mcp.mcp_client import mcp_client_session, get_mcp_tools, call_mcp_tool


async def test_send_email():
    """测试 send_email 工具"""
    print("=" * 50)
    print("测试 MCP send_email 工具")
    print("=" * 50)

    async with mcp_client_session() as session:
        # 1. 获取工具列表，确认 send_email 已注册
        tools = await get_mcp_tools(session)
        tool_names = [t["function"]["name"] for t in tools]
        print(f"\n可用工具: {tool_names}")

        if "send_email" not in tool_names:
            print("[ERROR] send_email 工具未找到!")
            return

        # 2. 测试发送邮件（请替换为真实的收件人邮箱）
        test_to = "2438935745@qq.com"  # 替换为真实收件人
        test_subject = "MCP 工具测试邮件"
        test_body = """这是一封通过 MCP send_email 工具发送的测试邮件。

如果你收到了这封邮件，说明工具配置正确！

---
发送时间: 测试时间
"""

        print(f"\n发送邮件至: {test_to}")
        print(f"主题: {test_subject}")

        result = await call_mcp_tool(session, "send_email", {
            "to": test_to,
            "subject": test_subject,
            "body": test_body
        })
        print(f"结果: {result}")


if __name__ == "__main__":
    asyncio.run(test_send_email())