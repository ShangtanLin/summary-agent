import httpx
import sys
import io
from pathlib import Path

# Windows 编码修复
if sys.platform == "win32":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

# 获取项目根目录的绝对路径
_project_root = Path(__file__).parent.parent


def fetch_zhihu_hot():
    """
    获取知乎实时热榜数据（同步版本）。

    返回：
        dict: {"success": bool, "data": list, "message": str}
    """
    # 1. 检查 Cookie 文件是否存在
    cookie_path = _project_root / "zhihu_cookie.txt"
    if not cookie_path.exists():
        print(f"[ERROR] 找不到 zhihu_cookie.txt，路径: {cookie_path}")
        return {"success": False, "data": [], "message": f"Cookie文件不存在"}

    with open(cookie_path, "r", encoding="utf-8") as f:
        cookie_str = f.read().strip()

    if not cookie_str:
        return {"success": False, "data": [], "message": "Cookie文件内容为空"}

    # 2. 配置请求头
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
        "Cookie": cookie_str,
        "Referer": "https://www.zhihu.com/hot",
        "Accept": "application/json, text/plain, */*"
    }

    # 3. 知乎热榜总榜接口
    url = "https://www.zhihu.com/api/v3/feed/topstory/hot-lists/total"

    try:
        with httpx.Client(headers=headers, timeout=10.0) as client:
            response = client.get(url)

            if response.status_code != 200:
                print(f"[ERROR] 请求失败，状态码: {response.status_code}")
                return {"success": False, "data": [], "message": f"请求失败，状态码: {response.status_code}"}

            data = response.json()
            items = data.get("data", [])

            print(f"\n=== 知乎实时热榜 ===\n")

            hot_results = []
            for i, item in enumerate(items[:10], 1):
                target = item.get("target", {})

                title = target.get("title")
                hot_value = item.get("detail_text")
                q_id = target.get("id")

                excerpt = target.get("excerpt")
                answer_count = target.get("answer_count", 0)
                follower_count = target.get("follower_count", 0)

                result_item = {
                    "rank": i,
                    "title": title,
                    "hot_value": hot_value,
                    "answer_count": answer_count,
                    "follower_count": follower_count,
                    "excerpt": excerpt[:100] if excerpt else "暂无摘要",
                    "url": f"https://www.zhihu.com/question/{q_id}"
                }
                hot_results.append(result_item)

                print(f"{i}. {title}")
                print(f"   热度: {hot_value} | 回答: {answer_count} | 关注: {follower_count}")

            return {"success": True, "data": hot_results, "message": "获取成功"}

    except Exception as e:
        print(f"[ERROR] 抓取异常: {e}")
        return {"success": False, "data": [], "message": f"抓取异常: {str(e)}"}


if __name__ == "__main__":
    result = fetch_zhihu_hot()
    if result["success"]:
        for item in result["data"]:
            print(f"{item['rank']}. {item['title']}")