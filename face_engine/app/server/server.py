"""HTTP/WebSocket API дополнения Face Engine.

Все запросы — с заголовком  Authorization: Bearer <токен>  (или ?token=<токен> — для проверки в браузере).

GET  /api/info                        версия, устройство (CPU/GPU), статистика базы
GET  /api/persons                     люди и незнакомцы из базы
POST /api/persons                     {"name", "images": [base64 JPEG…]} — добавить человека / фото
GET  /api/persons/{id}/photo.jpg      фото человека (лучший кадр или добавленное фото)
GET  /api/persons/{id}/angles         ракурсы человека (векторы с фото)
DELETE /api/persons/{id}/photo        убрать главное фото (лучший кадр незнакомца)
GET  /api/angles/{id}/photo.jpg       фото ракурса
DELETE /api/angles/{id}               удалить ракурс (последний нельзя)
POST /api/persons/delete_unknowns    удалить всех незнакомцев unknown_N
POST /api/streams/{id}/wake           {"seconds": 30} — анализировать каждый кадр, даже без движения
POST /api/persons/{id}/rename         {"name"} — переименовать (имя занято — объединить)
DELETE /api/persons/{id}              удалить человека
GET  /api/settings                    переключатели: {"remember_unknowns": true|false}
PUT  /api/settings                    изменить переключатели (сохраняются в /data/settings.json)
GET  /api/cameras                     камеры из config.yaml движка (без адресов)
PUT  /api/streams                     {"streams": [{"id", "kind": server|url|push, ...}]} — какие потоки нужны
GET  /api/state                       потоки и кто сейчас в кадре
POST /api/streams/{id}/frame          JPEG-кадр для потока вида push
GET  /api/streams/{id}/snapshot.jpg   кадр с рамками и именами
GET  /api/streams/{id}/mjpeg          видео с рамками и именами
GET  /api/ws                          WebSocket: hello, presence, streams, persons, settings, event
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hmac
import logging
import time
from dataclasses import asdict

import cv2
import numpy as np
from aiohttp import WSMsgType, web

from face_engine.events import FaceEvent

from . import __version__
from .service import FaceService, parse_zone

logger = logging.getLogger(__name__)

SERVICE = web.AppKey("service", FaceService)


def _jpeg(img: np.ndarray, quality: int = 80) -> bytes:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    return buf.tobytes() if ok else b""


class Hub:
    """Рассылка изменений всем подключённым клиентам WebSocket."""

    def __init__(self, service: FaceService, presence_timeout: float):
        self.service = service
        self.presence_timeout = presence_timeout
        self.clients: set[web.WebSocketResponse] = set()
        self.loop: asyncio.AbstractEventLoop | None = None
        self._presence: dict[str, list[dict]] = {}
        self._status: dict[str, dict] = {}
        self._persons: list[dict] = service.persons(with_photo=False)
        self._tasks: list[asyncio.Task] = []

    async def start(self) -> None:
        self.loop = asyncio.get_running_loop()
        self.service.events.subscribe(self._on_event)
        self._tasks = [asyncio.create_task(self._watch_presence()), asyncio.create_task(self._watch_db())]

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        for ws in list(self.clients):
            await ws.close()

    def snapshot(self) -> dict:
        return {"presence": self.service.presence(self.presence_timeout),
                "streams": self.service.streams_status()}

    async def broadcast(self, msg: dict) -> None:
        for ws in list(self.clients):
            try:
                await ws.send_json(msg)
            except (ConnectionError, RuntimeError):
                self.clients.discard(ws)

    def _on_event(self, event: FaceEvent) -> None:
        """Вызывается из потока обработки камеры."""
        data = asdict(event)
        data.pop("snapshot", None)  # путь внутри дополнения — Home Assistant он не нужен
        msg = {"type": "event", "event": data}
        if self.loop is not None:
            self.loop.call_soon_threadsafe(lambda: asyncio.ensure_future(self.broadcast(msg)))

    @staticmethod
    def _presence_key(items: list[dict]) -> list:
        return sorted((p["person_id"], p["name"], p["is_unknown"]) for p in items)

    @staticmethod
    def _status_key(status: dict[str, dict]) -> dict:
        """Что в состоянии камер стоит сообщать сразу: связь, ночной режим, зона."""
        return {k: (v["connected"], v["night"], v["zone"]) for k, v in status.items()}

    async def _watch_presence(self) -> None:
        """4 раза в секунду: кто появился или пропал из кадра, какие камеры на связи."""
        while True:
            await asyncio.sleep(0.25)
            try:
                presence = self.service.presence(self.presence_timeout)
                for sid, items in presence.items():
                    old = self._presence.get(sid)
                    if old is None or self._presence_key(old) != self._presence_key(items):
                        await self.broadcast({"type": "presence", "stream": sid, "present": items})
                self._presence = presence
                status = self.service.streams_status()
                self.service.visits.update(presence, {sid: st["night"] for sid, st in status.items()},
                                          tracks=self.service.track_logs(self.presence_timeout))
                if self._status_key(status) != self._status_key(self._status):
                    await self.broadcast({"type": "streams", "streams": status})
                self._status = status
            except Exception:
                logger.exception("Ошибка рассылки присутствия")

    @staticmethod
    def _persons_key(persons: list[dict]) -> list:
        return [(p["id"], p["name"], p["is_unknown"], p["embeddings"]) for p in persons]

    async def _watch_db(self) -> None:
        """Раз в 2 секунды: изменился ли список людей (новый незнакомец, новые ракурсы, переименование).
        Раз в минуту — ещё и «когда видели», если изменилось. Раз в час — удалить старых незнакомцев,
        раз в сутки (и через 10 минут после запуска) — склеить незнакомцев-дублей."""
        last_purge = last_sent = time.time()
        next_merge = time.time() + 600
        while True:
            await asyncio.sleep(2)
            try:
                await asyncio.to_thread(self.service.sync_db)
                if time.time() - last_purge > 3600:
                    await asyncio.to_thread(self.service.purge)
                    last_purge = time.time()
                if time.time() >= next_merge:
                    next_merge = time.time() + 86400
                    await asyncio.to_thread(self.service.merge_duplicate_unknowns)
                persons = self.service.persons(with_photo=False)
                changed = self._persons_key(persons) != self._persons_key(self._persons)
                seen_changed = [p["last_seen"] for p in persons] != [p["last_seen"] for p in self._persons]
                if changed or (seen_changed and time.time() - last_sent > 60):
                    self._persons, last_sent = persons, time.time()
                    full = await asyncio.to_thread(self.service.persons)
                    await self.broadcast({"type": "persons", "persons": full})
            except Exception:
                logger.exception("Ошибка проверки базы")


def create_app(service: FaceService, token: str, presence_timeout: float) -> web.Application:
    @web.middleware
    async def auth(request: web.Request, handler):
        given = request.headers.get("Authorization", "").removeprefix("Bearer ").strip() or request.query.get("token", "")
        if not hmac.compare_digest(given.encode(), token.encode()):
            return web.json_response({"error": "unauthorized"}, status=401)
        return await handler(request)

    app = web.Application(middlewares=[auth], client_max_size=64 * 1024 * 1024)
    hub = Hub(service, presence_timeout)
    app[SERVICE] = service

    def _stream(request: web.Request):
        stream = service.get(request.match_info["id"])
        if stream is None:
            raise web.HTTPNotFound(text="stream not found")
        return stream

    async def info(_request):
        return web.json_response({
            "version": __version__,
            "device": service.analyzer.device,
            "stats": service.db.stats(),
            "presence_timeout": presence_timeout,
            "settings": service.settings(),
        })

    async def get_settings(_request):
        return web.json_response(service.settings())

    async def put_settings(request):
        body = await request.json()
        if not isinstance(body, dict):
            return web.json_response({"error": "ожидается объект"}, status=400)
        try:
            result = await asyncio.to_thread(service.update_settings, body)
        except ValueError as e:
            return web.json_response({"error": str(e)}, status=400)
        await hub.broadcast({"type": "settings", "settings": result})
        return web.json_response(result)

    async def persons(_request):
        return web.json_response(service.persons())

    async def add_person(request):
        body = await request.json()
        try:
            images = [base64.b64decode(x) for x in body.get("images", [])]
            result = await asyncio.to_thread(service.enroll, str(body.get("name", "")), images)
        except (ValueError, binascii.Error) as e:
            return web.json_response({"error": str(e)}, status=400)
        return web.json_response(result)

    async def persons_sheet(_request):
        jpg = await asyncio.to_thread(service.persons_sheet)
        return web.Response(body=jpg, content_type="image/jpeg", headers={"Cache-Control": "no-store"})

    async def person_photo(request):
        path = await asyncio.to_thread(service.photo_path, int(request.match_info["pid"]))
        if path is None:
            return web.json_response({"error": "нет фото"}, status=404)
        return web.FileResponse(path, headers={"Content-Type": "image/jpeg", "Cache-Control": "no-store"})

    async def delete_unknowns(_request):
        count = await asyncio.to_thread(service.delete_unknowns)
        return web.json_response({"deleted": count})

    async def stats(request):
        try:
            days = max(1, min(180, int(request.query.get("days", 1))))
            person = int(request.query["person"]) if request.query.get("person") else None
        except ValueError:
            return web.json_response({"error": "days и person — числа"}, status=400)
        return web.json_response(await asyncio.to_thread(service.visits.stats, days, person))

    async def visit_photo(request):
        path = service.visit_photo(request.match_info["uid"])
        if path is None:
            return web.json_response({"error": "нет фото"}, status=404)
        return web.FileResponse(path, headers={"Content-Type": "image/jpeg", "Cache-Control": "no-store"})

    async def save_visit_face(request):
        try:
            body = await request.json()
            pid = int(body["person_id"]) if body.get("person_id") is not None else None
        except (ValueError, TypeError):
            return web.json_response({"error": "ожидается {\"name\": …, \"person_id\": число}"}, status=400)
        try:
            result = await asyncio.to_thread(service.save_visit_face, request.match_info["uid"],
                                             str(body.get("name", "")), pid)
        except KeyError as e:
            return web.json_response({"error": e.args[0]}, status=404)
        except ValueError as e:
            return web.json_response({"error": str(e)}, status=400)
        return web.json_response(result)

    async def merge_unknowns(_request):
        merged = await asyncio.to_thread(service.merge_duplicate_unknowns)
        return web.json_response({"merged": merged})

    async def wake(request):
        try:
            body = await request.json() if request.can_read_body else {}
            seconds = max(1.0, min(600.0, float(body.get("seconds", 30))))
        except (ValueError, TypeError):
            return web.json_response({"error": "seconds — число секунд"}, status=400)
        if not service.wake(request.match_info["id"], seconds):
            return web.json_response({"error": "stream not found"}, status=404)
        return web.json_response({"ok": True, "seconds": seconds})

    async def rename_person(request):
        body = await request.json()
        try:
            result = await asyncio.to_thread(service.rename, int(request.match_info["pid"]), str(body.get("name", "")))
        except KeyError as e:
            return web.json_response({"error": e.args[0]}, status=404)
        except ValueError as e:
            return web.json_response({"error": str(e)}, status=400)
        return web.json_response(result)

    async def delete_person(request):
        try:
            await asyncio.to_thread(service.delete, int(request.match_info["pid"]))
        except KeyError as e:
            return web.json_response({"error": e.args[0]}, status=404)
        return web.json_response({"ok": True})

    async def angles(request):
        try:
            return web.json_response(await asyncio.to_thread(service.angles, int(request.match_info["pid"])))
        except KeyError as e:
            return web.json_response({"error": e.args[0]}, status=404)

    async def angle_photo(request):
        path = await asyncio.to_thread(service.angle_photo, int(request.match_info["eid"]))
        if path is None:
            return web.json_response({"error": "нет фото"}, status=404)
        return web.FileResponse(path, headers={"Content-Type": "image/jpeg", "Cache-Control": "no-store"})

    async def delete_angle(request):
        try:
            return web.json_response(await asyncio.to_thread(service.delete_angle, int(request.match_info["eid"])))
        except KeyError as e:
            return web.json_response({"error": e.args[0]}, status=404)
        except ValueError as e:
            return web.json_response({"error": str(e)}, status=400)

    async def delete_main_photo(request):
        try:
            return web.json_response(await asyncio.to_thread(service.delete_main_photo, int(request.match_info["pid"])))
        except KeyError as e:
            return web.json_response({"error": e.args[0]}, status=404)

    async def cameras(_request):
        return web.json_response(service.server_cameras())

    async def put_streams(request):
        body = await request.json()
        streams = body.get("streams") if isinstance(body, dict) else None
        if not isinstance(streams, list):
            return web.json_response({"error": "ожидается {\"streams\": [...]}"}, status=400)
        status, errors = await asyncio.to_thread(service.set_streams, [s for s in streams if isinstance(s, dict)])
        return web.json_response({"streams": status, "errors": errors})

    async def state(_request):
        return web.json_response(hub.snapshot())

    async def frame(request):
        stream = _stream(request)
        if stream.spec["kind"] != "push":
            return web.json_response({"error": "stream is not push"}, status=409)
        data = await request.read()
        img = await asyncio.to_thread(cv2.imdecode, np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            return web.json_response({"error": "bad image"}, status=400)
        stream.source.push(img)
        return web.json_response({"ok": True})

    async def snapshot(request):
        stream = _stream(request)
        jpg = await asyncio.to_thread(lambda: _jpeg(stream.pipeline.render()))
        return web.Response(body=jpg, content_type="image/jpeg", headers={"Cache-Control": "no-store"})

    async def zone_preview(request):
        """Кадр с сеткой через 10 % и зоной ?zone=лево,верх,право,низ (доли 0–1); без zone — текущая зона."""
        stream = _stream(request)
        raw = request.query.get("zone")
        try:
            zone = parse_zone([float(v) for v in raw.split(",")]) if raw else stream.pipeline.zone
        except ValueError as e:
            return web.json_response({"error": str(e)}, status=400)
        jpg = await asyncio.to_thread(lambda: _jpeg(stream.pipeline.zone_preview(zone)))
        return web.Response(body=jpg, content_type="image/jpeg", headers={"Cache-Control": "no-store"})

    async def mjpeg(request):
        stream = _stream(request)
        resp = web.StreamResponse(headers={
            "Content-Type": "multipart/x-mixed-replace; boundary=frame",
            "Cache-Control": "no-store",
        })
        await resp.prepare(request)
        seq = 0
        try:
            while service.get(stream.id) is stream:
                seq = await asyncio.to_thread(stream.pipeline.wait_frame, seq, 2.0)
                jpg = await asyncio.to_thread(lambda: _jpeg(stream.pipeline.render()))
                await resp.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(jpg) + jpg + b"\r\n")
        except ConnectionResetError:
            pass
        return resp

    async def websocket(request):
        ws = web.WebSocketResponse(heartbeat=30)
        await ws.prepare(request)
        await ws.send_json({"type": "hello", "version": __version__, "device": service.analyzer.device,
                            "persons": service.persons(), "settings": service.settings(), **hub.snapshot()})
        hub.clients.add(ws)
        logger.info("Home Assistant подключился (%s)", request.remote)
        try:
            async for msg in ws:
                if msg.type == WSMsgType.ERROR:
                    break
        finally:
            hub.clients.discard(ws)
            logger.info("Home Assistant отключился (%s)", request.remote)
        return ws

    app.router.add_get("/api/info", info)
    app.router.add_get("/api/persons", persons)
    app.router.add_post("/api/persons", add_person)
    app.router.add_post("/api/persons/delete_unknowns", delete_unknowns)
    app.router.add_post("/api/persons/merge_unknowns", merge_unknowns)
    app.router.add_get("/api/stats", stats)
    app.router.add_get(r"/api/visits/photo/{uid:[0-9a-f]{16}}.jpg", visit_photo)
    app.router.add_post(r"/api/visits/photo/{uid:[0-9a-f]{16}}/save", save_visit_face)
    app.router.add_get("/api/persons/sheet.jpg", persons_sheet)
    app.router.add_get(r"/api/persons/{pid:\d+}/photo.jpg", person_photo)
    app.router.add_post(r"/api/persons/{pid:\d+}/rename", rename_person)
    app.router.add_delete(r"/api/persons/{pid:\d+}", delete_person)
    app.router.add_get(r"/api/persons/{pid:\d+}/angles", angles)
    app.router.add_delete(r"/api/persons/{pid:\d+}/photo", delete_main_photo)
    app.router.add_get(r"/api/angles/{eid:\d+}/photo.jpg", angle_photo)
    app.router.add_delete(r"/api/angles/{eid:\d+}", delete_angle)
    app.router.add_get("/api/settings", get_settings)
    app.router.add_put("/api/settings", put_settings)
    app.router.add_get("/api/cameras", cameras)
    app.router.add_put("/api/streams", put_streams)
    app.router.add_get("/api/state", state)
    app.router.add_post("/api/streams/{id}/frame", frame)
    app.router.add_post("/api/streams/{id}/wake", wake)
    app.router.add_get("/api/streams/{id}/snapshot.jpg", snapshot)
    app.router.add_get("/api/streams/{id}/zone.jpg", zone_preview)
    app.router.add_get("/api/streams/{id}/mjpeg", mjpeg)
    app.router.add_get("/api/ws", websocket)

    async def on_startup(_app):
        await hub.start()

    async def on_cleanup(_app):
        await hub.stop()
        await asyncio.to_thread(service.stop_all)

    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    return app
