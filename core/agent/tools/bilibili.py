# core/agent/tools/bilibili.py
async def fetch_bilibili_favorites(limit: int = 10):
    # 这里未来会放真实的 B 站 API 调用逻辑
    print(f"--- 🚀 正在调用 B 站接口获取 {limit} 条收藏 ---")
    return [
        {"title": "AI Agent 开发实战", "bv": "BV1xx1"},
        {"title": "Python 异步编程指南", "bv": "BV1xx2"},
        # ... 模拟数据
    ]