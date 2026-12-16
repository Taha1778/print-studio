"""Google Drive XLSX and native Google Sheets sync for the owner workbook."""

import os
import base64
import binascii
import json
import threading
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from urllib.parse import urlencode

from google.auth.transport.requests import Request as GoogleAuthRequest
from google.oauth2 import service_account


class DriveSyncError(OSError):
    pass


class DriveWorkbook:
    SCOPE = "https://www.googleapis.com/auth/drive"
    XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    SHEETS_MIME = "application/vnd.google-apps.spreadsheet"

    def __init__(self, file_id, credentials_path=None, *, credentials_info=None):
        self.file_id = file_id
        try:
            if credentials_info is not None:
                self.credentials = service_account.Credentials.from_service_account_info(
                    credentials_info, scopes=[self.SCOPE])
            else:
                # Compatibility for older deployments; Compose uses only the .env value.
                self.credentials = service_account.Credentials.from_service_account_file(
                    str(credentials_path), scopes=[self.SCOPE])
        except (OSError, ValueError, TypeError, AttributeError):
            raise DriveSyncError("Google Drive service-account configuration is invalid.") from None
        self.mime_type = None
        self.version = None
        self.etag = None
        self.cached_bytes = None
        self.lock = threading.RLock()

    @classmethod
    def from_env(cls):
        file_id = os.getenv("STUDIO_DRIVE_FILE_ID", "").strip()
        credentials_path = os.getenv("STUDIO_DRIVE_CREDENTIALS", "").strip()
        encoded = os.getenv("STUDIO_DRIVE_SERVICE_ACCOUNT_B64", "").strip()
        if not file_id:
            return None
        if encoded:
            try:
                info = json.loads(base64.b64decode(encoded, validate=True))
                if not isinstance(info, dict):
                    raise ValueError()
            except (ValueError, binascii.Error, UnicodeError):
                raise DriveSyncError("STUDIO_DRIVE_SERVICE_ACCOUNT_B64 must contain a base64-encoded service-account JSON object.") from None
            return cls(file_id, credentials_info=info)
        if not credentials_path:
            raise DriveSyncError("Set STUDIO_DRIVE_SERVICE_ACCOUNT_B64 in .env to enable Drive sync.")
        return cls(file_id, credentials_path)

    def _request(self, method, url, body=None, content_type=None, etag=None):
        if not self.credentials.valid:
            self.credentials.refresh(GoogleAuthRequest())
        headers = {"Authorization": f"Bearer {self.credentials.token}"}
        if content_type:
            headers["Content-Type"] = content_type
        if etag:
            headers["If-Match"] = etag
        request = Request(url, data=body, headers=headers, method=method)
        try:
            with urlopen(request, timeout=25) as response:
                return response.read(), response.headers
        except (HTTPError, URLError, TimeoutError) as exc:
            code = getattr(exc, "code", "network")
            raise DriveSyncError(f"Google Drive request failed ({code}); check Drive access and server connectivity.") from exc

    def _metadata(self):
        payload, headers = self._request(
            "GET",
            f"https://www.googleapis.com/drive/v3/files/{self.file_id}?fields=id,name,mimeType,version",
        )
        import json

        metadata = json.loads(payload)
        self.mime_type = metadata.get("mimeType")
        if self.mime_type not in (self.XLSX_MIME, self.SHEETS_MIME):
            raise DriveSyncError("The configured Drive file must be a Google Sheet or Excel .xlsx workbook.")
        if not metadata.get("version"):
            raise DriveSyncError("Google Drive did not return a workbook version for conflict checking.")
        return str(metadata["version"]), headers.get("ETag")

    def download(self):
        with self.lock:
            version, etag = self._metadata()
            if version == self.version and self.cached_bytes is not None:
                return version, self.cached_bytes
            native = getattr(self, "mime_type", None) == self.SHEETS_MIME
            url = f"https://www.googleapis.com/drive/v3/files/{self.file_id}"
            url += "/export?" + urlencode({"mimeType": self.XLSX_MIME}) if native else "?alt=media"
            payload, _ = self._request("GET", url)
            if native and self._metadata()[0] != version:
                raise DriveSyncError("Google Sheets changed during export. Retry the sync.")
            if not payload.startswith(b"PK"):
                raise DriveSyncError("The downloaded Drive file does not look like an .xlsx workbook.")
            self.version, self.etag, self.cached_bytes = version, etag, payload
            return version, payload

    def upload(self, payload, expected_version):
        with self.lock:
            current_version, etag = self._metadata()
            if current_version != str(expected_version):
                self.version, self.etag, self.cached_bytes = None, None, None
                raise DriveSyncError("The Drive workbook changed elsewhere. Refresh the dashboard and retry; nothing was uploaded.")
            if getattr(self, "mime_type", None) == self.SHEETS_MIME:
                self._upload_native(payload, expected_version)
                return
            self._request(
                "PATCH",
                f"https://www.googleapis.com/upload/drive/v3/files/{self.file_id}?uploadType=media",
                body=payload,
                content_type=self.XLSX_MIME,
                etag=etag,
            )
            self.version, self.etag = self._metadata()
            self.cached_bytes = payload

    def _upload_native(self, payload, expected_version):
        from native_sheets import build_requests
        if self.cached_bytes is None or self.version != str(expected_version):
            raise DriveSyncError("Download the latest Google Sheet before syncing changes.")
        metadata, _ = self._request(
            "GET", f"https://sheets.googleapis.com/v4/spreadsheets/{self.file_id}?" +
            urlencode({"fields": "sheets(properties),namedRanges"}))
        try:
            requests = build_requests(self.cached_bytes, payload, json.loads(metadata))
        except ValueError as exc:
            raise DriveSyncError(str(exc)) from exc
        # No native Sheets compare-and-swap exists here. Refuse known stale writes,
        # then patch only changed cells so unrelated edits are never replaced.
        if self._metadata()[0] != str(expected_version):
            self.version, self.etag, self.cached_bytes = None, None, None
            raise DriveSyncError("Google Sheets changed before writing. Retry the sync; nothing was uploaded.")
        if requests:
            try:
                self._request("POST", f"https://sheets.googleapis.com/v4/spreadsheets/{self.file_id}:batchUpdate",
                              body=json.dumps({"requests": requests}).encode(), content_type="application/json")
            finally:
                # Also invalidate on uncertain transport outcomes; always re-read on retry.
                self.version, self.etag, self.cached_bytes = None, None, None
