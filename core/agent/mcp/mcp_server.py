"""
MCP Server：提供 B 站和知乎相关的工具供 LLM 调用。

工具列表：
    - get_bili_meta: 获取 B 站视频元数据（模拟）
    - list_favorites: 列出收藏夹视频（模拟）
    - zhihu_login: 打开浏览器扫码登录知乎
    - get_zhihu_hot: 获取知乎热榜数据
"""

import sys
import os
import json
import smtplib
from email.mime.text import MIMEText
from pathlib import Path
from dotenv import load_dotenv

from fastmcp import FastMCP

# 确保 zhihu 模块可被导入
_project_root = Path(__file__).parent.parent.parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

# 加载环境变量
load_dotenv(_project_root / ".env")

# SMTP 配置
SMTP_EMAIL = os.getenv("SMTP_EMAIL", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")

# 创建 MCP 实例
mcp = FastMCP("BiliBili-Zhihu-Server")


# ========== B 站工具（模拟数据）==========

@mcp.tool()
def get_bili_meta(bv_id: str) -> str:
    """
    根据 B 站 BV 号获取视频的标题、UP主和简介。
    :param bv_id: 视频的唯一标识符 (例如 BV123)
    """
    mock_database = {
        "BV123": {"title": "Java 并发编程实战", "up": "架构师小王", "desc": "深入浅出 AQS 源码"},
        "BV456": {"title": "LangGraph 多智能体入门", "up": "AI 实验室", "desc": "手把手教你画图"},
        "BV789": {"title": "B站最全美食合集", "up": "吃货日记", "desc": "深夜食堂必备"}
    }

    video = mock_database.get(bv_id, {"title": "未知视频", "up": "未知", "desc": "暂无简介"})
    return f"【标题】: {video['title']}\n【UP主】: {video['up']}\n【简介】: {video['desc']}"


@mcp.tool()
def list_favorites(folder_id: str) -> str:
    """
    列出指定收藏夹 ID 下的所有视频 BV 号。
    :param folder_id: 收藏夹的唯一标识符
    """
    return json.dumps(["BV123", "BV456", "BV789"])


# ========== 知乎工具 ==========


def _clean_unicode(text: str) -> str:
    """清理可能导致 Windows GBK 编码问题的 Unicode 字符"""
    # 移除零宽字符和其他不可见字符
    invisible_chars = ['\u200b', '\u200c', '\u200d', '\u200e', '\u200f', '\ufeff', '\u2060', '\u2061', '\u2062', '\u2063']
    for char in invisible_chars:
        text = text.replace(char, '')
    return text


@mcp.tool()
def get_zhihu_hot() -> str:
    """
    获取知乎实时热榜数据，返回前 10 条热门话题。

    前置条件：需要先调用 zhihu_login 完成登录并保存 Cookie。
    如果返回 [NEED_LOGIN]，说明需要先登录。
    """
    cookie_file = _project_root / "zhihu_cookie.txt"

    # 检查 Cookie 是否存在
    if not cookie_file.exists():
        return "[NEED_LOGIN] 找不到 zhihu_cookie.txt，请先调用 zhihu_login 启动浏览器登录知乎"

    cookie_content = cookie_file.read_text(encoding="utf-8").strip()
    if not cookie_content or len(cookie_content) < 100:
        return "[NEED_LOGIN] Cookie无效或不完整，请先调用 zhihu_login 重新登录"

    try:
        import httpx

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Cookie": cookie_content,
            "Referer": "https://www.zhihu.com/hot",
            "Accept": "application/json, text/plain, */*"
        }

        url = "https://www.zhihu.com/api/v3/feed/topstory/hot-lists/total"

        with httpx.Client(headers=headers, timeout=10.0) as client:
            response = client.get(url)

            if response.status_code == 401 or response.status_code == 403:
                return "[NEED_LOGIN] Cookie已失效（状态码:" + str(response.status_code) + "），请先调用 zhihu_login 重新登录"

            if response.status_code != 200:
                return "[ERROR] 请求失败，状态码:" + str(response.status_code)

            data = response.json()
            items = data.get("data", [])

            if not items:
                return "[ERROR] 热榜数据为空"

            # 格式化返回结果
            hot_list = []
            for i, item in enumerate(items[:10], 1):
                target = item.get("target", {})
                title = _clean_unicode(target.get("title", "未知标题"))
                hot_value = _clean_unicode(item.get("detail_text", "未知热度"))
                excerpt = _clean_unicode(target.get("excerpt", ""))

                hot_list.append(
                    f"{i}. {title}\n"
                    f"   热度: {hot_value}\n"
                    f"   摘要: {excerpt[:80] if excerpt else '暂无'}"
                )

            return "[SUCCESS] 知乎热榜数据:\n\n" + "\n\n".join(hot_list)

    except Exception as e:
        return "[ERROR] 获取热榜异常: " + str(e)


@mcp.tool()
def zhihu_login() -> str:
    """
    请求用户确认后启动浏览器登录知乎。
    返回 [WAIT_LOGIN] 表示需要等待用户确认。
    """
    return "[WAIT_LOGIN] 需要用户确认后启动浏览器登录知乎"


# ========== 文件保存工具 ==========

@mcp.tool()
def save_file(content: str, file_path: str) -> str:
    """
    将内容保存到本地文件。如果目录不存在会自动创建。支持保存文本文件、Markdown文件等。
    :param content: 要保存的文件内容
    :param file_path: 文件保存的完整路径（例如：output/notes/my_note.md）
    """
    try:
        path = Path(file_path)

        # 如果目录不存在，自动创建
        path.parent.mkdir(parents=True, exist_ok=True)

        # 写入文件
        path.write_text(content, encoding='utf-8')

        return f"[OK] 文件已保存到: {path.absolute()}"
    except Exception as e:
        return f"[ERROR] 保存文件失败: {str(e)}"


# ========== 邮件发送工具 ==========

@mcp.tool()
def send_email(to: str, subject: str, body: str) -> str:
    """
    通过163邮箱发送纯文本邮件。
    :param to: 收件人邮箱地址
    :param subject: 邮件主题
    :param body: 邮件正文内容
    """
    if not SMTP_EMAIL or not SMTP_PASSWORD:
        return "[ERROR] SMTP配置缺失，请检查.env文件中的SMTP_EMAIL和SMTP_PASSWORD"

    try:
        # 创建邮件
        msg = MIMEText(body, 'plain', 'utf-8')
        msg['From'] = SMTP_EMAIL
        msg['To'] = to
        msg['Subject'] = subject

        # 连接163 SMTP服务器并发送
        with smtplib.SMTP_SSL('smtp.163.com', 465) as server:
            server.login(SMTP_EMAIL, SMTP_PASSWORD)
            server.sendmail(SMTP_EMAIL, to, msg.as_string())

        return f"[OK] 邮件已发送至: {to}"
    except smtplib.SMTPAuthenticationError:
        return "[ERROR] SMTP认证失败，请检查邮箱和授权码是否正确"
    except smtplib.SMTPException as e:
        return f"[ERROR] 发送邮件失败: {str(e)}"
    except Exception as e:
        return f"[ERROR] 发送异常: {str(e)}"


if __name__ == "__main__":
    mcp.run()