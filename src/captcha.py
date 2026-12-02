
import aiohttp
import config


SITEVERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


async def verify_turnstile(token: str) -> bool:
    """Verify a Turnstile token directly with Cloudflare."""

    if not token:
        print("Turnstile verification failed: missing token")
        return False

    if not config.TURNSTILE_SECRET_KEY:
        print("Turnstile verification failed: secret key is not configured")
        return False

    data = {
        "secret": config.TURNSTILE_SECRET_KEY,
        "response": token,
    }

    try:
        timeout = aiohttp.ClientTimeout(total=15)

        async with aiohttp.ClientSession(timeout=timeout) as client:
            async with client.post(SITEVERIFY_URL, data=data) as response:
                if response.status != 200:
                    print(
                        "Turnstile verification failed: "
                        f"Cloudflare returned HTTP {response.status}"
                    )
                    return False

                result = await response.json()

        if result.get("success") is True:
            print("Turnstile verification successful")
            return True

        print(
            "Turnstile verification failed:",
            result.get("error-codes", [])
        )
        return False

    except Exception as error:
        print(
            "Turnstile verification error:",
            f"{type(error).__name__}: {error}"
        )
        return False
