# config/redis_config.py
import os
from langgraph.checkpoint.redis.aio import AsyncRedisSaver
from dotenv import load_dotenv

load_dotenv()

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

# 全局持久化器实例
checkpointer: AsyncRedisSaver = None
# 用于保存上下文管理器，以便后续关闭
_saver_context = None


async def init_redis_checkpointer():
    global checkpointer, _saver_context

    # 1. 获取上下文管理器
    _saver_context = AsyncRedisSaver.from_conn_string(REDIS_URL)

    # 2. 【关键】手动进入异步上下文，获取真正的 Saver 对象
    checkpointer = await _saver_context.__aenter__()

    # 3. 现在 checkpointer 才是真正的 Saver 对象，可以调用 asetup
    await checkpointer.asetup()

    print(f"✅ Redis Checkpointer 异步连接已就绪: {REDIS_URL}")


async def close_redis_checkpointer():
    global _saver_context
    if _saver_context:
        # 手动退出上下文，它会自动关闭内部的 redis 连接
        await _saver_context.__aexit__(None, None, None)
        print("🛑 Redis 连接已安全关闭")