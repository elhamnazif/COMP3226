
import argparse
import asyncio
from playwright.async_api import async_playwright

from parse_qty import ITEMS_FILE, QTY_FILE
from testbed import add_base_url_argument, DEFAULT_BASE_URL

async def main(base_url=DEFAULT_BASE_URL):
    async with async_playwright() as p:
        browser = await p['chromium'].launch()
        page = await browser.new_page()

        ##Quantities
        await page.goto(f'{base_url}/api/quantitys', wait_until='networkidle')
        content = await page.content()

        fname = QTY_FILE

        with open(fname, 'w', encoding="utf-8") as f:
            f.write(content)

        print(f"Written quantities to {fname}")

        ##Item details
        await page.goto(f'{base_url}/rest/products/search', wait_until='networkidle')
        content = await page.content()

        fname = ITEMS_FILE

        with open(fname, 'w', encoding="utf-8") as f:
            f.write(content)

        print(f"Written items to {fname}")

        await browser.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Scrape stock levels and product details")
    add_base_url_argument(parser)
    asyncio.run(main(parser.parse_args().base_url))
