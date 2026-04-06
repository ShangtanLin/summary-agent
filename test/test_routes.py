# api/routes.py
from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from langchain_core.messages import HumanMessage
# 这里假设你已经定义了 Pydantic 模型和编译好了 agent_app
from schemas.chat import ChatRequest
from core.agent.graph import agent_app

router = APIRouter()

@router.post("/chat")
async def chat_endpoint(request: ChatRequest):
    async def event_generator():
        # 这里是 LangGraph 的流式输出逻辑
        async for msg, metadata in agent_app.astream(
            {"messages": [HumanMessage(content=request.query)]},
            config={"configurable": {"thread_id": request.thread_id}},
            stream_mode="messages"
        ):
            if msg.content:
                yield f"data: {msg.content}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")