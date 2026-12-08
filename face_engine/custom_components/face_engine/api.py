"""Клиент HTTP API дополнения Face Engine."""

from __future__ import annotations

import base64
from typing import Any

import aiohttp


class BridgeError(Exception):
    """Дополнение недоступно или ответило ошибкой."""


class BridgeAuthError(BridgeError):
    """Неверный токен."""


class FaceBridgeApi:
    def __init__(self, session: aiohttp.ClientSession, host: str, port: int, token: str) -> None:
        self.session = session
        self.base = f"http://{host}:{port}"
        self.headers = {"Authorization": f"Bearer {token}"}

    def url(self, path: str) -> str:
        return f"{self.base}{path}"

    async def _request(self, method: str, path: str, *, json: Any = None, data: bytes | None = None,
                       timeout: float = 10) -> Any:
        try:
            async with self.session.request(
                method, self.url(path), json=json, data=data, headers=self.headers,
                timeout=aiohttp.ClientTimeout(total=timeout),
            ) as resp:
                if resp.status == 401:
                    raise BridgeAuthError("Неверный токен")
                if resp.content_type == "application/json":
                    body = await resp.json()
                else:
                    body = await resp.read()
                if resp.status >= 400:
                    msg = body.get("error") if isinstance(body, dict) else resp.reason
                    raise BridgeError(f"{resp.status}: {msg}")
                return body
        except (aiohttp.ClientError, TimeoutError) as err:
            raise BridgeError(str(err) or type(err).__name__) from err

    async def info(self) -> dict:
        return await self._request("GET", "/api/info")

    async def persons(self) -> list[dict]:
        return await self._request("GET", "/api/persons")

    async def add_person(self, name: str, images: list[bytes]) -> dict:
        payload = {"name": name, "images": [base64.b64encode(i).decode() for i in images]}
        return await self._request("POST", "/api/persons", json=payload, timeout=120)

    async def person_photo(self, person_id: int) -> bytes:
        return await self._request("GET", f"/api/persons/{person_id}/photo.jpg")

    async def angles(self, person_id: int) -> dict:
        return await self._request("GET", f"/api/persons/{person_id}/angles")

    async def angle_photo(self, angle_id: int) -> bytes:
        return await self._request("GET", f"/api/angles/{angle_id}/photo.jpg")

    async def delete_angle(self, angle_id: int) -> dict:
        return await self._request("DELETE", f"/api/angles/{angle_id}")

    async def delete_main_photo(self, person_id: int) -> dict:
        return await self._request("DELETE", f"/api/persons/{person_id}/photo")

    async def persons_sheet(self) -> bytes:
        return await self._request("GET", "/api/persons/sheet.jpg", timeout=30)

    async def delete_unknowns(self) -> int:
        return (await self._request("POST", "/api/persons/delete_unknowns"))["deleted"]

    async def wake(self, stream_id: str, seconds: float) -> None:
        await self._request("POST", f"/api/streams/{stream_id}/wake", json={"seconds": seconds})

    async def rename_person(self, person_id: int, name: str) -> dict:
        return await self._request("POST", f"/api/persons/{person_id}/rename", json={"name": name})

    async def delete_person(self, person_id: int) -> None:
        await self._request("DELETE", f"/api/persons/{person_id}")

    async def set_settings(self, **changes: Any) -> dict:
        return await self._request("PUT", "/api/settings", json=changes)

    async def cameras(self) -> list[dict]:
        return await self._request("GET", "/api/cameras")

    async def set_streams(self, streams: list[dict]) -> dict:
        return await self._request("PUT", "/api/streams", json={"streams": streams}, timeout=30)

    async def push_frame(self, stream_id: str, image: bytes) -> None:
        await self._request("POST", f"/api/streams/{stream_id}/frame", data=image)

    async def snapshot(self, stream_id: str) -> bytes:
        return await self._request("GET", f"/api/streams/{stream_id}/snapshot.jpg")

    async def zone_preview(self, stream_id: str, zone: str | None = None) -> bytes:
        query = f"?zone={zone}" if zone else ""
        return await self._request("GET", f"/api/streams/{stream_id}/zone.jpg{query}")

    async def stats(self, days: int, person_id: int | None = None) -> dict:
        query = f"?days={days}" + (f"&person={person_id}" if person_id is not None else "")
        return await self._request("GET", f"/api/stats{query}", timeout=30)

    async def visit_photo(self, uid: str) -> bytes:
        return await self._request("GET", f"/api/visits/photo/{uid}.jpg")

    async def save_visit_face(self, uid: str, name: str, person_id: int | None) -> dict:
        return await self._request("POST", f"/api/visits/photo/{uid}/save",
                                   json={"name": name, "person_id": person_id}, timeout=30)

    async def merge_unknowns(self) -> list[dict]:
        return (await self._request("POST", "/api/persons/merge_unknowns", timeout=60))["merged"]

    def ws_connect(self) -> Any:
        return self.session.ws_connect(self.url("/api/ws"), headers=self.headers, heartbeat=30)

    def open_mjpeg(self, stream_id: str) -> Any:
        """Открыть MJPEG-поток с разметкой (без общего таймаута — поток бесконечный)."""
        return self.session.get(
            self.url(f"/api/streams/{stream_id}/mjpeg"), headers=self.headers,
            timeout=aiohttp.ClientTimeout(total=None, sock_connect=10, sock_read=30),
        )
