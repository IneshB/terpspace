"""Stands in for Upstash's REST API (https://upstash.com/docs/redis/features/restapi)."""

import json

import fakeredis
import httpx
import redis

from app.store import Store

TOKEN = "test-token"


class Upstash:
    def __init__(self) -> None:
        self.redis = fakeredis.FakeRedis(decode_responses=True)
        self.commands: list[str] = []
        self.down = False

    def store(self) -> Store:
        client = httpx.Client(transport=httpx.MockTransport(self.answer))
        return Store("https://store.example", TOKEN, client)

    def answer(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("https://store.example is down", request=request)
        if request.headers["authorization"] != f"Bearer {TOKEN}":
            return httpx.Response(401, json={"error": "Unauthorized"})
        body = json.loads(request.content)
        if request.url.path == "/pipeline":
            return httpx.Response(200, json=[self._run(command) for command in body])
        reply = self._run(body)
        return httpx.Response(400 if "error" in reply else 200, json=reply)

    def _run(self, command: list) -> dict:
        self.commands.append(command[0])
        try:
            result = self.redis.execute_command(*command)
        except redis.ResponseError as exc:
            return {"error": str(exc)}
        if isinstance(result, dict):  # The real one answers with a flat list.
            result = [x for pair in result.items() for x in pair]
        return {"result": "OK" if result is True else result}
