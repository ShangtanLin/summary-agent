"""
测试 MCP save_file 工具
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


async def test_save_file():
    """测试 save_file 工具"""
    print("=" * 50)
    print("测试 MCP save_file 工具")
    print("=" * 50)

    async with mcp_client_session() as session:
        # 1. 获取工具列表，确认 save_file 已注册
        tools = await get_mcp_tools(session)
        tool_names = [t["function"]["name"] for t in tools]
        print(f"\n可用工具: {tool_names}")

        if "save_file" not in tool_names:
            print("❌ save_file 工具未找到!")
            return

        # 2. 测试保存 markdown 文件
        test_content = """# 测试笔记

这是一个测试 markdown 文件。

## 内容示例

- 项目 1
- 项目 2
- 项目 3

### 代码块

```python
print("Hello, MCP!")
```
"""
        test_path = "D:/知乎热榜/mcp_test.md"

        print(f"\n保存内容到: {test_path}")
        result = await call_mcp_tool(session, "save_file", {
            "content": test_content,
            "file_path": test_path
        })
        print(f"结果: {result}")

        # 3. 验证文件是否真的创建了
        full_path = _project_root / test_path
        if full_path.exists():
            print(f"\n[OK] 文件创建成功!")
            print(f"文件大小: {full_path.stat().st_size} 字节")
            print(f"\n文件内容预览:")
            print("-" * 30)
            print(full_path.read_text(encoding='utf-8')[:200] + "...")
        else:
            print(f"\n[ERROR] 文件未找到: {full_path}")


if __name__ == "__main__":
    asyncio.run(test_save_file())