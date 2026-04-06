from playwright.sync_api import sync_playwright
import sys
import io
import traceback
from pathlib import Path

# Windows 编码修复
if sys.platform == "win32":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

# 获取项目根目录的绝对路径
_project_root = Path(__file__).parent.parent


def zhihu_simple_login():
    """
    登录知乎并保存Cookie（同步版本，适合在 MCP 工具中调用）。

    返回：
        dict: {"success": bool, "message": str}
    """
    try:
        with sync_playwright() as p:
            # 1. 启动浏览器
            print("[INFO] 正在启动浏览器...")
            browser = p.chromium.launch(headless=False)
            context = browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36"
            )
            page = context.new_page()

            # 2. 打开登录页
            print("[INFO] 正在打开知乎登录页...")
            page.goto("https://www.zhihu.com/signin", timeout=30000)

            print("\n" + "=" * 30)
            print("[ACTION] 请在弹出的浏览器中完成【扫码登录】")
            print("[ACTION] 登录成功后浏览器会自动关闭")
            print("=" * 30 + "\n")

            # 3. 等待登录成功
            print("[INFO] 等待登录完成...")

            try:
                # 登录成功后会跳转到知乎首页
                page.wait_for_url("https://www.zhihu.com/", timeout=300000)
                logged_in = True
                print(f"[INFO] 登录成功，当前URL: {page.url}")
            except Exception as e:
                print(f"[DEBUG] 等待超时: {e}")
                logged_in = False

            if not logged_in:
                browser.close()
                return {"success": False, "message": "登录超时，请在5分钟内完成扫码"}

            print("[SUCCESS] 登录成功！正在保存 Cookie...")

            # 4. 保存 Cookie
            cookies = context.cookies()
            cookie_str = "; ".join([f"{c['name']}={c['value']}" for c in cookies])

            cookie_path = _project_root / "zhihu_cookie.txt"
            with open(cookie_path, "w", encoding="utf-8") as f:
                f.write(cookie_str)

            print(f"[SUCCESS] Cookie已保存，路径: {cookie_path}")
            print(f"[DEBUG] Cookie长度: {len(cookie_str)} 字符")

            # 5. 关闭浏览器
            browser.close()

            return {"success": True, "message": "登录成功，Cookie已保存"}

    except Exception as e:
        print(f"[ERROR] 登录异常: {e}")
        traceback.print_exc()
        return {"success": False, "message": f"登录异常: {str(e)}"}


if __name__ == "__main__":
    result = zhihu_simple_login()
    print(f"\n最终结果: {result}")