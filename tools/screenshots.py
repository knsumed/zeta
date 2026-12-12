#!/usr/bin/env python3
"""Capture the TUI screens to docs/screenshots/*.png (needs textual, and node with playwright)."""
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "installer"))
from zeta_installer.app import Menu, Run, Zeta  # noqa: E402

OUT = ROOT / "docs" / "screenshots"
SIZE = (100, 40)


async def shots(theme):
    app = Zeta()
    app.cfg["theme"] = theme
    svgs = {}
    async with app.run_test(size=SIZE) as pilot:
        app.refresh_css()
        await pilot.pause(0.6)
        svgs["1-splash"] = app.export_screenshot()
        while not (isinstance(app.screen, Menu) and app.screen.query("#menu Label")):
            await pilot.pause(0.2)
        app.cfg.update(disk="/dev/nvme0n1", username="ana", password="x", desktop="hyprland", kernel="cachyos")
        await pilot.press("down", "down", "down")
        await pilot.pause(0.3)
        svgs["2-menu"] = app.export_screenshot()
        app.screen.ask("desktop")
        await pilot.pause(0.3)
        svgs["3-question"] = app.export_screenshot()
        await pilot.press("escape")
        app.screen.ask("logo")
        await pilot.pause(0.3)
        svgs["4-logo"] = app.export_screenshot()
        await pilot.press("escape")
        app.screen.ask("timezone")
        await pilot.pause(0.3)
        await pilot.press(*"europe/b")
        await pilot.pause(0.3)
        svgs["7-filter"] = app.export_screenshot()
        await pilot.press("escape")
        menu = app.screen.query_one("#menu")
        menu.index = len(menu.children) - 2          # the Install entry: summary of every answer
        await pilot.pause(0.3)
        svgs["5-summary"] = app.export_screenshot()
        await pilot.press("i")
        await pilot.pause(0.3)
        await pilot.press("down", "enter")
        while not (isinstance(app.screen, Run) and app.screen.finished):
            await pilot.pause(0.2)
        svgs["6-install"] = app.export_screenshot()
    return svgs


JS = """
const { chromium } = require('playwright');
const fs = require('fs');
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ deviceScaleFactor: 2 });
  for (const svg of process.argv.slice(1)) {
    await page.setContent("<body style='margin:0'>" + fs.readFileSync(svg, 'utf8') + "</body>");
    await (await page.$('svg')).screenshot({ path: svg.replace(/\\.svg$/, '.png') });
    fs.unlinkSync(svg);
  }
  await browser.close();
})();
"""


async def main():
    import subprocess
    OUT.mkdir(parents=True, exist_ok=True)
    files = []
    for theme in ("dark", "light"):
        for name, svg in (await shots(theme)).items():
            path = OUT / f"{theme}-{name}.svg"
            path.write_text(svg)
            files.append(str(path))
    subprocess.run(["node", "-e", JS, *files], check=True)
    print("\n".join(f.replace(".svg", ".png") for f in files))


asyncio.run(main())
