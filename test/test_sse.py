# api/routes.py
from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from langchain_core.messages import HumanMessage
from schemas.chat import ChatRequest
# 核心：直接引入编译好的 agent_app，它里面已经包装了 model
from core.agent.graph import agent_app

router = APIRouter()

@router.post("/chat")
async def chat_endpoint(request: ChatRequest):
    async def event_generator():
        # 我们调用 agent_app 的流式方法
        # stream_mode="messages" 会流式输出模型生成的每一个 Token
        async for msg, metadata in agent_app.astream(
            {"messages": [HumanMessage(content=request.query)], "user_id": request.user_id},
            config={"configurable": {"thread_id": request.thread_id}},
            stream_mode="messages"
        ):
            # msg 是 BaseMessage 类型的对象
            if msg.content:
                yield f"data: {msg.content}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")