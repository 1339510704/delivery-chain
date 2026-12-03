"""抓取华为云大赛赛题页面全文 + 背后接口响应（仅本地分析用）"""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

URL = "https://developer.huaweicloud.com/competition/information/1300000328/html5"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
OUT = Path(__file__).parent / "competition_raw"
OUT.mkdir(exist_ok=True)

responses = []
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=EDGE, headless=True)
    ctx = browser.new_context(viewport={"width": 1440, "height": 1000},
                              user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
    page = ctx.new_page()

    def on_resp(r):
        u = r.url
        if "hdcompetitionservice" in u or "get-ainfo" in u:
            try:
                body = r.text()
            except Exception as e:
                body = f"<ERR {e}>"
            responses.append({"url": u, "status": r.status, "body": body})

    page.on("response", on_resp)
    try:
        page.goto(URL, wait_until="domcontentloaded", timeout=60000)
    except Exception as e:
        print("goto:", e)
    page.wait_for_timeout(12000)
    # 尝试滚动加载全部内容
    for _ in range(8):
        page.mouse.wheel(0, 1600)
        page.wait_for_timeout(600)
    text = page.locator("body").inner_text()
    (OUT / "page_text.txt").write_text(text, encoding="utf-8")
    (OUT / "api.json").write_text(json.dumps(responses, ensure_ascii=False, indent=2), encoding="utf-8")
    page.screenshot(path=str(OUT / "page.png"), full_page=True)
    print("TEXT_LEN", len(text), "RESPONSES", len(responses))
    for r in responses:
        print(r["status"], r["url"][:120], len(r["body"]))
    browser.close()
