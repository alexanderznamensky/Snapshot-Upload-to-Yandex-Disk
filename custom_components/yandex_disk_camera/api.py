from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any, Callable
from datetime import timedelta
from urllib.parse import quote

import aiohttp

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util
from homeassistant.helpers.event import async_track_time_interval

from .const import (
    ATTR_CAMERA_ENTITY,
    ATTR_DISK_PATH,
    ATTR_DURATION,
    ATTR_LAST_ERROR,
    ATTR_LAST_FILENAME,
    ATTR_LAST_PATH,
    ATTR_LAST_UPLOAD,
    ATTR_STATUS_CODE,
    ATTR_UPLOAD_IN_PROGRESS,
    ATTR_AUTO_UPLOAD_INTERVAL,
    CONF_AUTO_UPLOAD_INTERVAL,
    CONF_CAMERA_ENTITY,
    CONF_DISK_PATH,
    CONF_FILENAME,
    DEFAULT_FILENAME,
    DEFAULT_CAMERA_TIMEOUT,
    YANDEX_API_BASE,
)

_LOGGER = logging.getLogger(__name__)


class YandexDiskCameraError(Exception):
    """Base integration error."""


class UploadAlreadyRunning(YandexDiskCameraError):
    """Raised when upload is already running."""


@dataclass(slots=True)
class UploadResult:
    ok: bool
    status: str
    filename: str | None = None
    disk_path: str | None = None
    status_code: int | None = None
    error: str | None = None
    duration: float | None = None


class YandexDiskCameraManager:
    """Upload snapshots from HA camera entities to Yandex Disk."""

    def __init__(self, hass: HomeAssistant, entry) -> None:
        self.hass = hass
        self.entry = entry
        self.session = async_get_clientsession(hass)
        self._lock = asyncio.Lock()
        self._listeners: list[Callable[[], None]] = []
        self._status: dict[str, Any] = {
            "state": "idle",
            ATTR_LAST_UPLOAD: None,
            ATTR_LAST_FILENAME: None,
            ATTR_LAST_PATH: None,
            ATTR_LAST_ERROR: None,
            ATTR_STATUS_CODE: None,
            ATTR_CAMERA_ENTITY: self.config(CONF_CAMERA_ENTITY),
            ATTR_DISK_PATH: self.config(CONF_DISK_PATH),
            ATTR_DURATION: None,
            ATTR_UPLOAD_IN_PROGRESS: False,
            ATTR_AUTO_UPLOAD_INTERVAL: self.config(CONF_AUTO_UPLOAD_INTERVAL, 0),
        }
        self._remove_auto_upload: Callable[[], None] | None = None


    async def async_start_auto_upload(self) -> None:
        """Start periodic auto upload when enabled in options."""
        self.async_stop_auto_upload()
        interval = int(self.config(CONF_AUTO_UPLOAD_INTERVAL, 0) or 0)
        self._set_status(self.state, **{ATTR_AUTO_UPLOAD_INTERVAL: interval})
        if interval <= 0:
            return

        async def _periodic_upload(now) -> None:  # noqa: ANN001
            if self.in_progress:
                self._set_status(
                    "busy",
                    **{
                        ATTR_LAST_ERROR: "Auto upload skipped: previous upload is still running.",
                        ATTR_UPLOAD_IN_PROGRESS: True,
                    },
                )
                return
            await self.async_upload()

        self._remove_auto_upload = async_track_time_interval(
            self.hass,
            _periodic_upload,
            timedelta(seconds=interval),
        )

    @callback
    def async_stop_auto_upload(self) -> None:
        """Stop periodic auto upload."""
        if self._remove_auto_upload is not None:
            self._remove_auto_upload()
            self._remove_auto_upload = None

    def config(self, key: str, default: Any | None = None) -> Any:
        if key in self.entry.options:
            return self.entry.options[key]
        return self.entry.data.get(key, default)

    @property
    def state(self) -> str:
        return self._status.get("state", "unknown")

    @property
    def status_attributes(self) -> dict[str, Any]:
        attrs = dict(self._status)
        attrs.pop("state", None)
        return attrs

    @property
    def in_progress(self) -> bool:
        return self._lock.locked()

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(listener)

        @callback
        def remove_listener() -> None:
            if listener in self._listeners:
                self._listeners.remove(listener)

        return remove_listener

    @callback
    def _notify(self) -> None:
        for listener in list(self._listeners):
            listener()

    @callback
    def _set_status(self, state: str, **attrs: Any) -> None:
        self._status["state"] = state
        self._status.update(attrs)
        self._notify()

    async def async_test_connection(self) -> None:
        """Validate token with a lightweight API call."""
        headers = self._headers(self.config("token"))
        async with self.session.get("https://cloud-api.yandex.net/v1/disk", headers=headers) as resp:
            if resp.status >= 400:
                text = await resp.text()
                raise YandexDiskCameraError(f"Yandex Disk token check failed: HTTP {resp.status}: {text[:300]}")

    async def async_upload(
        self,
        *,
        camera_entity: str | None = None,
        disk_path: str | None = None,
        filename: str | None = None,
    ) -> UploadResult:
        """Take a snapshot and upload it to Yandex Disk."""
        if self._lock.locked():
            self._set_status(
                "busy",
                **{
                    ATTR_LAST_ERROR: "Upload is already running; skipped duplicate call.",
                    ATTR_UPLOAD_IN_PROGRESS: True,
                },
            )
            raise UploadAlreadyRunning("Upload is already running")

        async with self._lock:
            start = time.monotonic()
            camera_entity = camera_entity or self.config(CONF_CAMERA_ENTITY)
            disk_path = self._normalize_path(disk_path or self.config(CONF_DISK_PATH))
            filename = filename or self.config(CONF_FILENAME, DEFAULT_FILENAME)
            self._set_status(
                "uploading",
                **{
                    ATTR_LAST_ERROR: None,
                    ATTR_CAMERA_ENTITY: camera_entity,
                    ATTR_DISK_PATH: disk_path,
                    ATTR_LAST_FILENAME: filename,
                    ATTR_UPLOAD_IN_PROGRESS: True,
                },
            )

            try:
                image_bytes = await self._async_get_camera_image(camera_entity)
                await self._async_create_folder(disk_path)
                full_path = f"{disk_path.rstrip('/')}/{filename}"
                status_code = await self._async_upload_bytes(full_path, image_bytes, True)
                duration = round(time.monotonic() - start, 3)
                uploaded_at = dt_util.now().isoformat(timespec="seconds")
                self._set_status(
                    "ok",
                    **{
                        ATTR_LAST_UPLOAD: uploaded_at,
                        ATTR_LAST_FILENAME: filename,
                        ATTR_LAST_PATH: full_path,
                        ATTR_LAST_ERROR: None,
                        ATTR_STATUS_CODE: status_code,
                        ATTR_CAMERA_ENTITY: camera_entity,
                        ATTR_DISK_PATH: disk_path,
                        ATTR_DURATION: duration,
                        ATTR_UPLOAD_IN_PROGRESS: False,
                    },
                )
                return UploadResult(True, "ok", filename, full_path, status_code, None, duration)
            except Exception as err:  # noqa: BLE001
                duration = round(time.monotonic() - start, 3)
                error_text = str(err)
                _LOGGER.exception("Failed to upload camera snapshot to Yandex Disk")
                self._set_status(
                    "error",
                    **{
                        ATTR_LAST_ERROR: error_text,
                        ATTR_STATUS_CODE: getattr(err, "status", None),
                        ATTR_CAMERA_ENTITY: camera_entity,
                        ATTR_DISK_PATH: disk_path,
                        ATTR_DURATION: duration,
                        ATTR_UPLOAD_IN_PROGRESS: False,
                    },
                )
                return UploadResult(False, "error", filename, None, getattr(err, "status", None), error_text, duration)

    async def _async_get_camera_image(self, camera_entity: str) -> bytes:
        """Get still image bytes from a Home Assistant camera entity."""
        try:
            from homeassistant.components.camera import async_get_image
        except ImportError as err:
            raise YandexDiskCameraError("Home Assistant camera helper async_get_image is unavailable") from err

        timeout = self._effective_camera_timeout()
        try:
            image = await async_get_image(self.hass, camera_entity, timeout=timeout)
        except TypeError:
            image = await async_get_image(self.hass, camera_entity)
        content = getattr(image, "content", None)
        if not content:
            raise YandexDiskCameraError(f"Camera {camera_entity} returned an empty image")
        return content


    def _effective_camera_timeout(self) -> int:
        """Return camera snapshot timeout derived from auto upload interval.

        If automatic upload is enabled, the camera timeout should not be longer
        than the upload interval. Otherwise one slow camera response can make
        every next interval tick skip because the previous upload is still busy.
        """
        interval = int(self.config(CONF_AUTO_UPLOAD_INTERVAL, 0) or 0)
        if interval > 0:
            return max(1, min(DEFAULT_CAMERA_TIMEOUT, interval))
        return DEFAULT_CAMERA_TIMEOUT

    async def _async_create_folder(self, path: str) -> None:
        headers = self._headers(self.config("token"))
        url = f"{YANDEX_API_BASE}?path={quote(path, safe='')}"
        async with self.session.put(url, headers=headers) as resp:
            if resp.status in (201, 409):
                return
            text = await resp.text()
            raise YandexDiskCameraError(f"Could not create Yandex Disk folder {path}: HTTP {resp.status}: {text[:300]}")

    async def _async_upload_bytes(self, full_path: str, image_bytes: bytes, overwrite: bool) -> int:
        headers = self._headers(self.config("token"))
        upload_url = (
            f"{YANDEX_API_BASE}/upload?path={quote(full_path, safe='')}&overwrite={'true' if overwrite else 'false'}"
        )
        async with self.session.get(upload_url, headers=headers) as resp:
            payload = await resp.json(content_type=None)
            if resp.status >= 400 or "href" not in payload:
                raise YandexDiskCameraError(f"Could not get Yandex Disk upload link: HTTP {resp.status}: {payload}")
            href = payload["href"]

        async with self.session.put(
            href,
            data=image_bytes,
            headers={"Content-Type": "image/jpeg"},
        ) as resp:
            if resp.status not in (200, 201, 202):
                text = await resp.text()
                raise YandexDiskCameraError(f"Could not upload file to Yandex Disk: HTTP {resp.status}: {text[:300]}")
            return resp.status

    @staticmethod
    def _headers(token: str) -> dict[str, str]:
        return {
            "Authorization": f"OAuth {token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    @staticmethod
    def _normalize_path(path: str) -> str:
        path = (path or "/").strip()
        if not path.startswith("/"):
            path = f"/{path}"
        return path.rstrip("/") or "/"
