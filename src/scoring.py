"""Where the detection occurs.

on_request(event) is called after every request with a dict:
    time, session, method, path, status, ms, score, action
bot_score(session) is called before each request and should return
0 (human) to 1 (bot).
"""


def on_request(event):
    pass


def bot_score(session):
    return 0.0
