import uuid
import json
import traceback
import subprocess
import sys
from pathlib import Path
from fastapi import APIRouter, HTTPException, BackgroundTasks, UploadFile, File, Response
from fastapi.responses import StreamingResponse
from langchain_core.messages import HumanMessage, AIMessage, trim_messages, RemoveMessage

# 导入业务组件
from core.agent.graph import workflow
import config.redis_config as redis_config
import config.cancel_config as cancel_config
from schemas.chat import ChatRequest
from schemas.user import RegisterRequest, LoginRequest, UpdateUserRequest, UserResponse, LoginResponse
from schemas.conversation import UpdateTitleRequest
from services.sync_service import sync_service
from services.user_service import user_service
from models.conversation import ConversationStatus


router = APIRouter()

# 项目根目录
_project_root = Path(__file__).parent.parent

# Redis 消息修剪器（与 intent.py 保持一致）
REDIS_TRIMMER = trim_messages(
    max_tokens=10,
    strategy="last",
    token_counter=len,
    include_system=True,
)


@router.post("/chat")   # async 表示异步函数，不阻塞服务器
async def chat(request: ChatRequest):  # 传入一个ChatRequest类型的变量，命名为request

    # 这里的agent_app是编译后的图对象

    # 每次请求编译一次保证 checkpointer 状态最新  #构建可执行的图结构，配置并检查
    agent_app = workflow.compile(checkpointer=redis_config.checkpointer)

    current_thread_id = request.thread_id or str(uuid.uuid4()) # 获取或创建新的id作为线程id
    is_new_session = request.thread_id is None #判断是否为新会话

    # 初始化状态字典，传递给langgraph图的初始状态，定义了图的输入数据结构
    initial_input = { #HumanMessage是langchain的一个类，用于标识用户消息
        "messages": [HumanMessage(content=request.query)], #用户当前消息，后续会把LLM和用户所有对话追加到这里
        "user_id": request.user_id, #用户标识
        "thread_id": current_thread_id, #会话ID，用于取消生成时检查标志
        "current_intent": "",       # 意图标签，由 Intent 节点填充
        "plan": [],                 # 任务清单，由 Planner 节点填充
        "current_step_index": 0,    # 执行进度索引
        "intermediate_steps": [],   # 中间数据存储
        "long_term_memory": "",     # 长期记忆
        "video_context": []         # 视频上下文
    }
    config = {"configurable": {"thread_id": current_thread_id}} #指定会话id，让langgraph知道要操作哪份redis中的数据

    async def event_generator():
        # 跟踪是否已输出实际对话内容（不包括进度信号）
        has_content = False
        # 跟踪已发送给前端的内容（用于中断时保存）
        sent_content_buffer = ""

        # 1. 如果是新会话，先下发 Thread ID
        if is_new_session:
            yield f"data: [THREAD_ID]:{current_thread_id}\n\n"

        # 初始化取消标志为 False
        cancel_config.clear_cancel(current_thread_id)
        cancel_config.clear_response_saved(current_thread_id)

        try:
            async for event in agent_app.astream_events(
                    initial_input,
                    config=config,
                    version="v2"
            ):
                # --- 检查取消标志 ---
                if cancel_config.is_cancelled(current_thread_id):
                    # 清除取消标志，避免节点内部重复处理
                    cancel_config.clear_cancel(current_thread_id)
                    # 判断是否需要保存内容
                    if sent_content_buffer:
                        # 有已发送的内容，保存这部分回复
                        print(f"--- ⏹️ 用户中断，保存已发送内容 (长度: {len(sent_content_buffer)}) ---")
                        cancel_config.mark_response_saved(current_thread_id)
                        await agent_app.aupdate_state(
                            config,
                            {"messages": [AIMessage(content=sent_content_buffer)]},
                            as_node="worker"
                        )
                    elif not cancel_config.has_response_saved(current_thread_id):
                        # 没有内容且节点也没保存，保存中断消息
                        await agent_app.aupdate_state(
                            config,
                            {"messages": [AIMessage(content="请求已中断")]},
                            as_node="worker"
                        )
                    # 未输出任何内容时，返回中断提示（带标签用于前端识别）
                    if not has_content:
                        yield f"data: [CANCELLED]:请求已中断\n\n"
                    print(f"--- ⏹️ 用户中断生成: {current_thread_id} ---")
                    break

                kind = event.get("event")
                name = event.get("name")
                data = event.get("data", {})

                # --- 场景 A：捕获所有节点的【进度信号】 ---
                if kind == "on_chain_end":
                    if name in ["intent", "planner", "worker", "normal_chat"]:
                        output = data.get("output")
                        print(f"--- 🔍 on_chain_end: name={name}, output type={type(output)} ---")

                        # 提取 messages（兼容 Command 和 dict）
                        messages = []
                        if isinstance(output, dict):
                            messages = output.get("messages", [])
                        else:
                            update_dict = getattr(output, "update", None)
                            if isinstance(update_dict, dict):
                                messages = update_dict.get("messages", [])
                            print(f"--- 🔍 update_dict: {update_dict}, messages count: {len(messages)} ---")

                        for msg in messages:
                            if hasattr(msg, "content"):
                                content = msg.content
                                # 检查是否是进度信号
                                if content.startswith(("RUNNING_", "COMPLETED_", "ERROR_", "[PLAN]:")):
                                    print(f"--- 📡 推送进度信号: {content[:50]}... ---")
                                    yield f"data: {content}\n\n"
                                # 检查是否是需要用户确认的消息
                                elif hasattr(msg, 'additional_kwargs') and msg.additional_kwargs.get('confirm_action'):
                                    action = msg.additional_kwargs.get('confirm_action')
                                    print(f"--- 📡 推送确认请求: {action} ---")
                                    # 如果内容以 [CONFIRM_MSG]: 开头，提取实际内容
                                    if content.startswith("[CONFIRM_MSG]:"):
                                        actual_content = content[len("[CONFIRM_MSG]:"):]
                                        yield f"data: [CONFIRM]:{action}:{actual_content}\n\n"
                                    else:
                                        yield f"data: [CONFIRM]:{action}:{content}\n\n"

                # --- 场景 B：捕获 LLM【流式输出】 ---
                elif kind == "on_chat_model_stream":
                    tags = event.get("tags", [])

                    # 只发送 worker 和 normal_chat 标签的回复给前端
                    # 过滤 planner、intent 以及工具调用循环中的输出
                    if not any(tag in tags for tag in ["worker", "normal_chat"]):
                        continue

                    chunk = data.get("chunk")
                    if chunk and hasattr(chunk, "content"):
                        content = chunk.content
                        if content:
                            # 过滤掉意图标签和 planner 标签的流式输出（兜底）
                            intent_keywords = ["NORMAL_CHAT", "VIDEO_SEARCH", "VIDEO_SUMMARY", "CHITCHAT"]
                            planner_keywords = ["FETCH_COLLECTION", "SEARCH", "SUMMARY", "RESPOND"]
                            if any(keyword in content for keyword in intent_keywords + planner_keywords):
                                continue
                            # 过滤 planner 输出的参数片段（格式如 "]: xxx"）
                            if content.strip().startswith("]:"):
                                continue
                            # 单独的方括号也跳过
                            if content.strip() in ["[", "]", "]:"]:
                                continue
                            # 按换行符拆分，每个元素前（除了第一个）表示有换行符
                            lines = content.split('\n')
                            for i, line in enumerate(lines):
                                # 不是第一个元素，说明前面有换行符
                                if i > 0:
                                    # 收集换行符到缓冲区
                                    sent_content_buffer += "\n"
                                    yield f"data: [NEWLINE]\n\n"
                                if line:
                                    # 标记已输出实际对话内容
                                    has_content = True
                                    # 收集内容到缓冲区
                                    sent_content_buffer += line
                                    yield f"data: {line}\n\n"

        except Exception as e:
            print(f"--- ❌ Streaming Error ---")
            traceback.print_exc()
            yield f"data: [ERROR]:服务器内部错误\n\n"
        finally:
            # --- 对话结束，同步到 PostgreSQL ---
            try:
                # 从 Redis 读取最新状态
                state = await agent_app.aget_state(config)
                if state and state.values:
                    await sync_service.sync_from_state(
                        thread_id=current_thread_id,
                        user_id=request.user_id,
                        state=state.values
                    )
                    print(f"--- ✅ 已同步到 PostgreSQL: {current_thread_id} ---")

                    # --- 修剪 Redis 中的消息，过滤进度信号，只保留最近10条有效对话 ---
                    messages = state.values.get("messages", [])
                    # 过滤掉进度信号类消息
                    filtered_messages = []
                    for msg in messages:
                        content = msg.content if hasattr(msg, "content") else str(msg)
                        if content.startswith(("RUNNING_", "COMPLETED_", "ERROR_", "[PLAN]:", "[THREAD_ID]:", "[CONFIRM_MSG]:", "[CANCELLED]:", "[NEWLINE]")):
                            continue
                        filtered_messages.append(msg)

                    # 修剪到10条
                    trimmed_messages = REDIS_TRIMMER.invoke(filtered_messages)

                    # 判断是否需要更新（有进度信号被过滤 或 消息被修剪）
                    need_update = len(filtered_messages) != len(messages) or len(trimmed_messages) != len(filtered_messages)

                    if need_update:
                        # 使用 RemoveMessage 机制删除所有现有消息
                        # 需要先删除，再添加修剪后的消息
                        delete_operations = [RemoveMessage(id=msg.id) for msg in messages if hasattr(msg, 'id') and msg.id]

                        # 先删除所有消息
                        if delete_operations:
                            await agent_app.aupdate_state(config, {"messages": delete_operations})

                        # 再添加修剪后的消息
                        await agent_app.aupdate_state(config, {"messages": trimmed_messages})
                        print(f"--- 🧹 已修剪 Redis 消息: {len(messages)} -> {len(trimmed_messages)} 条 (过滤 {len(messages) - len(filtered_messages)} 条进度信号) ---")
            except Exception as sync_error:
                print(f"--- ⚠️ 同步失败（不影响用户）: {sync_error} ---")
            # 逐步读取生成器产生的内容，并返回给前端，直到生成器结束
    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.get("/debug/redis/{thread_id}")
async def debug_redis_messages(thread_id: str):
    """
    调试接口：查看 Redis 中某会话的消息数量和内容摘要。
    """
    try:
        agent_app = workflow.compile(checkpointer=redis_config.checkpointer)
        config = {"configurable": {"thread_id": thread_id}}
        state = await agent_app.aget_state(config)

        if state is None or not state.values:
            return {"error": "会话不存在"}

        messages = state.values.get("messages", [])
        result = []
        for i, msg in enumerate(messages):
            content = msg.content if hasattr(msg, "content") else str(msg)
            result.append({
                "index": i,
                "type": msg.type if hasattr(msg, "type") else "unknown",
                "content_preview": content[:50] + "..." if len(content) > 50 else content
            })

        return {
            "thread_id": thread_id,
            "total_messages": len(messages),
            "messages": result
        }
    except Exception as e:
        return {"error": str(e)}


@router.post("/stop/{thread_id}")
async def stop_generation(thread_id: str):
    """
    停止指定会话的生成过程。

    参数：
        thread_id: 会话ID

    返回：
        status: 操作状态
    """
    cancel_config.set_cancel(thread_id)
    print(f"--- ⏹️ 设置取消标志: {thread_id} ---")
    return {"status": "stopped", "thread_id": thread_id}


@router.get("/history/{thread_id}")
async def get_history(thread_id: str):
    """
    获取指定会话的历史消息记录。

    参数：
        thread_id: 会话ID

    返回：
        history: 消息列表，每条消息包含 type 和 content
    """
    try:
        # 编译图（需要 checkpointer 才能读取状态）
        agent_app = workflow.compile(checkpointer=redis_config.checkpointer)

        # 从 Redis 读取该 thread_id 的状态
        config = {"configurable": {"thread_id": thread_id}}
        state = await agent_app.aget_state(config)

        if state is None or not state.values:
            raise HTTPException(status_code=404, detail="会话不存在或已过期")

        # 提取 messages 字段
        messages = state.values.get("messages", [])
        print(f"--- 🔍 History: messages count = {len(messages)} ---")
        for i, msg in enumerate(messages):
            content = msg.content if hasattr(msg, "content") else str(msg)
            print(f"--- 🔍 History[{i}]: {content[:50]}... ---")

        # 格式化返回给前端
        history = []
        for msg in messages:
            # 跳过带有 skip_history 标记的消息
            if hasattr(msg, 'additional_kwargs') and msg.additional_kwargs.get('skip_history'):
                continue

            content = msg.content if hasattr(msg, "content") else str(msg)
            # 只过滤确认消息
            if content and not content.startswith("[CONFIRM_MSG]:"):
                history.append({
                    "type": msg.type,  # "human" 或 "ai" 或 "system"
                    "content": content
                })

        return {"thread_id": thread_id, "history": history}

    except HTTPException:
        raise
    except Exception as e:
        print(f"--- ❌ 获取历史记录失败: {e} ---")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="获取历史记录失败")


@router.post("/zhihu/confirm")
async def zhihu_login_confirm():
    """
    用户确认后启动浏览器登录知乎。
    """
    login_script = _project_root / "zhihu" / "zhihu_login_test.py"

    if not login_script.exists():
        raise HTTPException(status_code=500, detail=f"登录脚本不存在")

    subprocess.Popen(
        [sys.executable, str(login_script)],
        cwd=str(_project_root)
    )

    return {"status": "success", "message": "浏览器已启动，请扫码登录"}


# ==================== PostgreSQL 查询接口 ====================

@router.get("/conversations/{user_id}")
async def get_user_conversations(
    user_id: str,
    limit: int = 10,
    offset: int = 0
):
    """
    获取用户的所有会话列表。

    参数：
        user_id: 用户唯一标识
        limit: 返回数量限制（默认20）
        offset: 分页偏移量

    返回：
        conversations: 会话列表
    """
    try:
        conversations = await sync_service.get_user_conversations(
            user_id=user_id,
            limit=limit,
            offset=offset,
            status=ConversationStatus.ACTIVE
        )

        result = []
        for conv in conversations:
            result.append({
                "thread_id": conv.thread_id,
                "title": conv.title,
                "created_at": conv.created_at.isoformat(),
                "updated_at": conv.updated_at.isoformat()
            })

        return {"user_id": user_id, "conversations": result, "total": len(result)}

    except Exception as e:
        print(f"--- ❌ 获取用户会话列表失败: {e} ---")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="获取会话列表失败")


@router.get("/messages/{thread_id}")
async def get_messages_from_pg(thread_id: str):
    """
    从 PostgreSQL 获取会话的所有消息（长期存储）。

    参数：
        thread_id: 会话ID

    返回：
        messages: 消息列表
    """
    try:
        messages = await sync_service.get_messages(thread_id)

        result = []
        for msg in messages:
            result.append({
                "id": msg.id,
                "role": msg.role if isinstance(msg.role, str) else msg.role.value,
                "content": msg.content,
                "created_at": msg.created_at.isoformat()
            })

        return {"thread_id": thread_id, "messages": result}

    except Exception as e:
        print(f"--- ❌ 获取消息失败: {e} ---")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="获取消息失败")


@router.put("/conversation/{thread_id}/title")
async def update_conversation_title(thread_id: str, request: UpdateTitleRequest):
    """
    更新会话标题。

    参数：
        thread_id: 会话ID
        request: 标题请求（title）

    返回：
        status: 操作状态
        thread_id: 会话ID
        title: 新标题
    """
    try:
        success = await sync_service.update_title(thread_id, request.title)
        if not success:
            raise HTTPException(status_code=404, detail="会话不存在")
        return {"thread_id": thread_id, "title": request.title}

    except HTTPException:
        raise
    except Exception as e:
        print(f"--- ❌ 更新会话标题失败: {e} ---")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="更新会话标题失败")


@router.delete("/conversation/{thread_id}")
async def delete_conversation(thread_id: str):
    """
    删除指定会话（软删除）。

    参数：
        thread_id: 会话ID

    返回：
        thread_id: 会话ID
    """
    try:
        success = await sync_service.delete_conversation(thread_id)
        if not success:
            return Response(status_code=404)
        return {"thread_id": thread_id}

    except Exception as e:
        print(f"--- ❌ 删除会话失败: {e} ---")
        traceback.print_exc()
        return Response(status_code=500)


# ==================== 用户模块接口 ====================

@router.post("/register")
async def register(request: RegisterRequest):
    """
    用户注册。

    参数：
        request: 注册请求（phone, username, password）

    返回：
        user_id: 用户ID
        username: 用户名
        message: 注册成功提示
    """
    try:
        user = await user_service.create_user(request)
        return {
            "user_id": user.user_id,
            "username": user.username
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        print(f"--- ❌ 注册失败: {e} ---")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="注册失败")


@router.post("/login")
async def login(request: LoginRequest):
    """
    用户登录。

    参数：
        request: 登录请求（phone, password）

    返回：
        user_id: 用户ID
        username: 用户名
        message: 登录成功提示
    """
    try:
        user = await user_service.login(request.phone, request.password)
        if not user:
            raise HTTPException(status_code=401, detail="手机号或密码错误")
        return LoginResponse(
            user_id=user.user_id,
            username=user.username
        )
    except HTTPException:
        raise
    except Exception as e:
        print(f"--- ❌ 登录失败: {e} ---")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="登录失败")


@router.get("/user/{user_id}", response_model=UserResponse)
async def get_user(user_id: str):
    """
    获取用户信息。

    参数：
        user_id: 用户ID

    返回：
        用户详细信息
    """
    try:
        user = await user_service.get_user_by_id(user_id)
        if not user:
            raise HTTPException(status_code=404, detail="用户不存在")
        return UserResponse(
            user_id=user.user_id,
            phone=user.phone,
            username=user.username,
            avatar_url=user.avatar_url,
            preferences=user.preferences,
            created_at=user.created_at.isoformat()
        )
    except HTTPException:
        raise
    except Exception as e:
        print(f"--- ❌ 获取用户信息失败: {e} ---")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="获取用户信息失败")


@router.put("/user/{user_id}")
async def update_user(user_id: str, request: UpdateUserRequest):
    """
    更新用户信息。

    参数：
        user_id: 用户ID
        request: 更新请求（username, avatar_url, preferences）

    返回：
        更新后的用户信息
    """
    try:
        user = await user_service.update_user(user_id, request)
        if not user:
            raise HTTPException(status_code=404, detail="用户不存在")
        return {
            "user_id": user.user_id,
            "username": user.username,
            "avatar_url": user.avatar_url,
            "preferences": user.preferences,
            "message": "更新成功"
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:
        print(f"--- ❌ 更新用户信息失败: {e} ---")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="更新用户信息失败")


@router.delete("/user/{user_id}")
async def delete_user(user_id: str):
    """
    删除用户（软删除）。

    参数：
        user_id: 用户ID

    返回：
        status: 操作状态
    """
    try:
        success = await user_service.delete_user(user_id)
        if not success:
            raise HTTPException(status_code=404, detail="用户不存在")
        return {"status": "deleted", "user_id": user_id}
    except HTTPException:
        raise
    except Exception as e:
        print(f"--- ❌ 删除用户失败: {e} ---")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail="删除用户失败")


# ==================== 文件上传接口 ====================

@router.post("/upload/avatar")
async def upload_avatar(file: UploadFile = File(...)):
    """
    上传头像图片。

    参数：
        file: 图片文件（支持 jpg、png、gif）

    返回：
        avatar_url: 图片访问 URL
    """
    # 检查文件类型
    allowed_types = ["image/jpeg", "image/png", "image/gif"]
    if file.content_type not in allowed_types:
        raise HTTPException(status_code=400, detail="只支持 jpg、png、gif 格式图片")

    # 生成文件名（UUID + 原扩展名）
    ext = file.filename.split(".")[-1] if "." in file.filename else "jpg"
    filename = f"{uuid.uuid4()}.{ext}"

    # 保存路径
    save_path = Path("static/avatars") / filename

    # 写入文件
    content = await file.read()
    with open(save_path, "wb") as f:
        f.write(content)

    # 返回访问 URL
    avatar_url = f"/static/avatars/{filename}"
    return {"avatar_url": avatar_url}
