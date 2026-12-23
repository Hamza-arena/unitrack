"""Capture raw portal pages without depending on portal-specific markup.

Only generic semantic elements are read here.  University class names, IDs,
and layout-specific DOM paths are intentionally avoided so a visual redesign
does not break the raw capture stage.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from playwright.async_api import async_playwright


async def grab_raw(page_url: str, session_cookies: list[dict]) -> dict:
    """Capture visible text, tables, links, and a content hash from a page.

    Generic body/table/anchor elements are used instead of CSS classes or DOM
    hierarchy because university portals frequently redesign their markup.
    """
    partial: dict[str, Any] = {
        "url": page_url,
        "full_text": "",
        "tables_html": [],
        "links": [],
        "html_hash": "",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    browser: Any = None

    try:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True)
            try:
                context = await browser.new_context()
                await context.add_cookies(session_cookies)
                page = await context.new_page()
                await page.goto(
                    page_url,
                    wait_until="networkidle",
                    timeout=30_000,
                )

                partial["full_text"] = await page.inner_text("body")

                tables = page.locator("table")
                for index in range(await tables.count()):
                    partial["tables_html"].append(
                        await tables.nth(index).evaluate(
                            "(element) => element.outerHTML"
                        )
                    )

                links = page.locator("a")
                for index in range(await links.count()):
                    link = links.nth(index)
                    partial["links"].append(
                        {
                            "text": await link.inner_text(),
                            "href": await link.get_attribute("href") or "",
                        }
                    )

                content = await page.content()
                partial["html_hash"] = hashlib.md5(
                    content.encode("utf-8")
                ).hexdigest()
            finally:
                await browser.close()
        return partial
    except Exception as error:
        if browser is not None:
            try:
                await browser.close()
            except Exception:
                pass
        return {"error": str(error), **partial}


async def grab_multiple(urls: list[str], cookies: list[dict]) -> list[dict]:
    """Capture URLs concurrently while limiting active portal work to three."""
    semaphore = asyncio.Semaphore(3)

    async def guarded(url: str) -> dict:
        """Capture one URL while holding the shared concurrency limit."""
        async with semaphore:
            return await grab_raw(url, cookies)

    return await asyncio.gather(*(guarded(url) for url in urls))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Capture a raw portal page.")
    parser.add_argument("page_url")
    parser.add_argument("cookies_json", type=Path)
    args = parser.parse_args()

    with args.cookies_json.open("r", encoding="utf-8") as cookie_file:
        cookies = json.load(cookie_file)
    if not isinstance(cookies, list):
        raise ValueError("The cookies JSON file must contain a list.")

    result = asyncio.run(grab_raw(args.page_url, cookies))
    print("keys:", list(result.keys()))
    print("full_text_length:", len(result.get("full_text", "")))
