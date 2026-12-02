
"""Protect checkout against duplicate requests and stock races."""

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
    return (
        request.method == "POST"
        and CHECKOUT.match(request.path) is not None
    )


async def get_json(request, path):
    headers = {
        "Authorization": request.headers.get("Authorization", ""),
        "Accept": "application/json",
        "Accept-Encoding": "identity",
    }

    async with request.app["client"].get(
        config.UPSTREAM + path,
        headers=headers,
    ) as resp:
        if resp.status != 200:
            raise web.HTTPBadGateway(
                text=f"Checkout guard upstream request failed: {resp.status}"
            )

        try:
            return await resp.json()
        except (ValueError, UnicodeDecodeError):
            raise web.HTTPBadGateway(
                text="Checkout guard received invalid JSON from upstream"
            )


async def checkout(request, body, forward):
    match = CHECKOUT.match(request.path)

    if not match:
        return web.json_response(
            {"error": "invalid checkout path"},
            status=400,
        ), "invalid_checkout"

    basket_id = match.group(1)

    if basket_id in busy_baskets:
        return web.json_response(
            {"error": "checkout already in progress"},
            status=409,
        ), "duplicate_checkout"

    busy_baskets.add(basket_id)

    try:
        basket = await get_json(
            request,
            f"/rest/basket/{basket_id}",
        )

        basket_data = basket.get("data") if isinstance(basket, dict) else None

        if not isinstance(basket_data, dict):
            return web.json_response(
                {"error": "Unable to retrieve basket data"},
                status=400,
            ), "invalid_basket"

        products = basket_data.get("Products")

        if not isinstance(products, list) or not products:
            return web.json_response(
                {"error": "Basket is empty or invalid"},
                status=400,
            ), "empty_or_invalid_basket"

        wanted = {}

        for product in products:
            if not isinstance(product, dict):
                return web.json_response(
                    {"error": "Invalid basket product"},
                    status=400,
                ), "invalid_basket_product"

            product_id = product.get("id")
            basket_item = product.get("BasketItem")

            if (
                product_id is None
                or not isinstance(basket_item, dict)
                or not isinstance(basket_item.get("quantity"), int)
                or basket_item["quantity"] <= 0
            ):
                return web.json_response(
                    {"error": "Invalid basket item quantity"},
                    status=400,
                ), "invalid_basket_item"

            wanted[product_id] = basket_item["quantity"]

        async with AsyncExitStack() as stack:
            # Lock products in a consistent order to avoid deadlocks.
            for product_id in sorted(wanted):
                await stack.enter_async_context(
                    product_locks[product_id]
                )

            quantities = await get_json(
                request,
                "/api/Quantitys/",
            )

            quantity_data = (
                quantities.get("data")
                if isinstance(quantities, dict)
                else None
            )

            if not isinstance(quantity_data, list):
                raise web.HTTPBadGateway(
                    text="Checkout guard received invalid stock data"
                )

            stock = {
                item["ProductId"]: item["quantity"]
                for item in quantity_data
                if isinstance(item, dict)
                and "ProductId" in item
                and "quantity" in item
            }

            if any(
                stock.get(product_id, 0) < quantity
                for product_id, quantity in wanted.items()
            ):
                return web.json_response(
                    {"error": "out of stock"},
                    status=409,
                ), "out_of_stock"

            return await forward(request, body), "forwarded"

    finally:
        busy_baskets.discard(basket_id)
