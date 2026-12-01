import base64
import json


def session_id(request):
    """User id from Juice Shop's login token, or the client IP if logged out."""
    auth = request.headers.get("Authorization", "")
    token = auth.removeprefix("Bearer ") or request.cookies.get("token")
    if token:
        try:
            # don't need to verify the signature cuz Juice Shop already does that
            payload = token.split(".")[1]
            payload += "=" * (-len(payload) % 4)  # JWTs drop the base64 padding
            return f"user-{json.loads(base64.urlsafe_b64decode(payload))['data']['id']}"
        except (IndexError, KeyError, TypeError, ValueError):
            pass
    return f"ip-{request.remote}"
