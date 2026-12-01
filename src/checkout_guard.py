"""Stops the two checkout races from the mid-term (Table 2).

1. Same basket checked out several times at once -> only the first goes through.
2. Several buyers racing for the last unit -> checkouts for the same product
   run one at a time, and stock is re-checked first. Juice Shop only checks
   stock when an item is added to the basket, not at checkout.
"""

import asyncio
import re
from collections import defaultdict
from contextlib import AsyncExitStack

from aiohttp import web

import config

CHECKOUT = re.compile(r"^/rest/basket/(\d+)/checkout$")

busy_baskets = set()
product_locks = defaultdict(asyncio.Lock)


def is_checkout(request):
    return request.method == "POST" and CHECKOUT.match(request.path) is not None


async def get_json(request, path):
    # the shared client doesn't unzip responses, so ask for plain JSON here
    headers = {"Authorization": request.headers.get("Authorization", ""), "Accept-Encoding": "identity"}
    async with request.app["client"].get(config.UPSTREAM + path, headers=headers) as resp:
        return await resp.json()


async def checkout(request, body, forward):
    basket_id = CHECKOUT.match(request.path).group(1)
    if basket_id in busy_baskets:
        return web.json_response({"error": "checkout already in progress"}, status=409), "duplicate_checkout"

    busy_baskets.add(basket_id)
    try:
        basket = await get_json(request, f"/rest/basket/{basket_id}")
        wanted = {p["id"]: p["BasketItem"]["quantity"] for p in basket["data"]["Products"]}

        async with AsyncExitStack() as stack:
            # always lock in the same order so two checkouts can't deadlock
            for product_id in sorted(wanted):
                await stack.enter_async_context(product_locks[product_id])

            quantities = await get_json(request, "/api/Quantitys/")
            stock = {q["ProductId"]: q["quantity"] for q in quantities["data"]}
            if any(stock.get(pid, 0) < qty for pid, qty in wanted.items()):
                return web.json_response({"error": "out of stock"}, status=409), "out_of_stock"

            return await forward(request, body), "forwarded"
    finally:
        busy_baskets.discard(basket_id)
