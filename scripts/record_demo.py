"""Optional browser screen recording for demo. Requires playwright + installed Chromium."""
import asyncio,subprocess,sys,time,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
async def main():
 from playwright.async_api import async_playwright
 proc=subprocess.Popen([sys.executable,str(ROOT/'app/server.py')],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 await asyncio.sleep(1.5)
 try:
  async with async_playwright() as p:
   browser=await p.chromium.launch(headless=True, executable_path='/usr/bin/chromium', args=['--no-sandbox'])
   ctx=await browser.new_context(viewport={'width':1440,'height':900})
   page=await ctx.new_page(); await page.goto('http://127.0.0.1:8765'); await page.wait_for_timeout(1200)
   await page.screenshot(path=str(ROOT/'demo'/'01-overview.png'))
   await page.get_by_text('询单决策',exact=False).first.click(); await page.wait_for_timeout(500); await page.get_by_role('button',name='运行交期评估').click(); await page.wait_for_timeout(1200)
   await page.screenshot(path=str(ROOT/'demo'/'02-inquiry.png'))
   await page.get_by_text('订单跟踪',exact=False).first.click(); await page.wait_for_timeout(900); await page.screenshot(path=str(ROOT/'demo'/'03-orders.png'))
   await page.get_by_text('系统连接',exact=False).first.click(); await page.wait_for_timeout(900); await page.screenshot(path=str(ROOT/'demo'/'04-connectors.png'))
   await page.get_by_text('Agent 协作',exact=False).first.click(); await page.wait_for_timeout(900); await page.get_by_role('button',name='运行演示工作流').click(); await page.wait_for_timeout(1500)
   await page.screenshot(path=str(ROOT/'demo'/'05-agents.png'))
   await ctx.close(); await browser.close()
  print('Screenshots captured; use ffmpeg to assemble a silent visual walkthrough.')
 finally:
  proc.terminate(); proc.wait(timeout=5)
if __name__=='__main__': asyncio.run(main())
