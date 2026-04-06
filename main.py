import uvicorn
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from config.redis_config import init_redis_checkpointer, close_redis_checkpointer
from api.routes import router as chat_router

# 1. 定义生命周期管理 (必须在 FastAPI 实例化之前定义)
@asynccontextmanager    #保证redis启动一次后一直保持
async def lifespan(app: FastAPI):
    # 此时异步 Event Loop 已就绪，初始化 Redis
    print("🚀 正在初始化 Redis Checkpointer...")
    await init_redis_checkpointer()
    yield
    # 应用关闭时断开连接
    print("🛑 正在关闭 Redis 连接...")
    await close_redis_checkpointer()

# 2. 初始化唯一的一个 FastAPI 应用
app = FastAPI(
    title="BiliBili AI Agent Service",
    description="基于 LangGraph + MCP + FastAPI 的视频总结与话题推送助手",
    version="1.0.0",
    lifespan=lifespan  # 将生命周期挂载到这里
)

# 3. 配置跨域 (CORS)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 4. 注册路由 (保持前缀一致)
app.include_router(chat_router, prefix="/api/v1", tags=["Chat"])

# 5. 健康检查接口
@app.get("/health")
async def health_check():
    return {"status": "ok", "message": "Service is running"}

if __name__ == "__main__":
    # 6. 启动服务
    # 注意：uvicorn.run 参数如果是字符串 "main:app"，reload 才能生效
    uvicorn.run("main:app", host="0.0.0.0", port=9000, reload=True)