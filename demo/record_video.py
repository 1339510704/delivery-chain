"""录制交付链真实操作过程，逐帧截图供 ffmpeg 合成 1080P 演示视频。"""
from pathlib import Path
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:5000"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
OUT = Path(__file__).parent / "video_frames"
OUT.mkdir(exist_ok=True)
# 不删除旧帧：同名覆盖即可，避免触发批量删除保护

FPS = 8
FRAME = [0]
SKIP = 0  # 从头录；已有帧直接覆盖，不做批量删除

SUB_CSS = (
    "position:fixed;bottom:36px;left:5%;width:90%;background:rgba(15,20,30,.88);"
    "color:#fff;font-family:'Microsoft YaHei',sans-serif;font-size:34px;"
    "padding:18px 26px;text-align:center;line-height:1.45;z-index:99999;"
    "border-radius:4px;box-sizing:border-box"
)

def sub(page, text):
    page.evaluate(
        """({t, css}) => {
          let d = document.getElementById('videoSub');
          if (!d) { d = document.createElement('div'); d.id='videoSub'; document.body.appendChild(d); }
          d.style.cssText = css; d.textContent = t;
        }""",
        {"t": text, "css": SUB_CSS},
    )

def shoot(page, seconds):
    for _ in range(int(seconds * FPS)):
        if FRAME[0] >= SKIP:
            page.screenshot(path=str(OUT / f"f_{FRAME[0]:05d}.jpg"), type="jpeg", quality=72)
        FRAME[0] += 1

def nav(page, view):
    page.click(f'a[data-view="{view}"]')
    page.wait_for_timeout(700)

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=EDGE, headless=True,
                                args=["--window-size=1920,1080"])
    ctx = browser.new_context(viewport={"width": 1920, "height": 1080},
                              device_scale_factor=1)
    page = ctx.new_page()

    def scene(text, seconds, action=None):
        action()
        sub(page, text)
        shoot(page, seconds)

    page.goto(URL, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_selector("#nav", timeout=60000)
    page.wait_for_timeout(3000)

    scene("计划部每天打开的第一个页面：准时率、延误、瓶颈负荷和人工与算法的对比。", 11,
          lambda: nav(page, "dash"))

    scene("订单来自 SAP 销售订单。本系统只回答两个问题：能不能接，哪天交。", 12,
          lambda: nav(page, "orders"))

    def pull():
        page.click("#btnOrdPull")
        page.wait_for_timeout(2500)
    scene("从 SAP OData 拉回销售订单，字段映射自动完成，不重复录入。", 12, pull)

    def calc():
        page.locator("tr[data-order]").first.click()
        page.wait_for_timeout(500)
        page.click("#btnOrdCalc")
        page.wait_for_timeout(4000)
    scene("选中一张询单，7+1 个 Agent 开始协同：校验、商务、价格、物料、排程、答复。", 18, calc)

    scene("交期答复单给出最早、最可能、最晚三档，把握度逐项可拆解，前提条件写清楚。", 16,
          lambda: page.wait_for_timeout(300))

    def sched():
        nav(page, "schedule")
        page.wait_for_timeout(2500)
    scene("排程做到工序级、分钟级：机台互斥、前后道转运、换型建模，模拟退火优化六千次。", 17, sched)

    def hots1():
        nav(page, "hots")
        page.wait_for_timeout(800)
        page.click("#btnInsert")
        page.wait_for_timeout(2000)
    scene("急单插进来了。异常 Agent 算出影响范围，并给出三个选项和各自代价。", 18, hots1)

    def hots2():
        page.locator("#hots1Body .opt").first.click()
        page.wait_for_timeout(400)
        page.click("#btnDecide")
        page.wait_for_timeout(3500)
    scene("计划专员拍板。系统局部重排，生成 V2 答复单，全过程写入审计，AI 不私自改口。", 18, hots2)

    def rsi():
        nav(page, "rsi")
        page.wait_for_timeout(700)
        page.click("#btnDetect")
        page.wait_for_timeout(2500)
        ap = page.query_selector("[data-approve]")
        if ap:
            ap.click()
            page.wait_for_timeout(1800)
    scene("预测偏差进入 RSI 闭环，人工审阅后成为规则，真实扣减下一次答复的把握度。", 16, rsi)

    def eco():
        nav(page, "eco")
        page.wait_for_timeout(900)
        b = page.query_selector("#ecoGrid [data-probe]")
        if b:
            b.click()
            page.wait_for_timeout(1800)
    scene("openJiuwen 组件现场验真：真实调用、调用次数和流水，界面上都能看到。", 14, eco)

    scene("交付链：让交期承诺有依据、有前提、有人负责。", 10,
          lambda: page.wait_for_timeout(300))

    browser.close()

Path("video_log.txt").write_text(f"FRAMES {FRAME[0]}\n", encoding="utf-8")
