"""Visitor sessions of the public demo.

Every visitor gets an unguessable session ID and a database of their own. The ownership check is
the lookup itself: an ID from another session does not exist in this visitor's database.
"""

import hashlib
import secrets
import shutil
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from opspilot.config import Settings
from opspilot.rag.embeddings import LsaEmbedder
from opspilot.rag.retriever import HybridRetriever
from opspilot.service import BusyError, OpsPilotService
from opspilot.store import Store


class SessionError(Exception):
    """The session ID is missing, unknown or expired."""


@dataclass
class _Session:
    service: OpsPilotService
    folder: Path
    created: float
    last_seen: float


class SessionManager:
    def __init__(
        self,
        settings: Settings,
        retriever: Callable[[], HybridRetriever] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.settings = settings
        self._clock = clock
        self._retriever = retriever or _load_once()
        self._temporary = tempfile.TemporaryDirectory(
            prefix="opspilot-demo-", ignore_cleanup_errors=True
        )
        self._slots = threading.BoundedSemaphore(settings.max_investigations)
        self._lock = threading.Lock()
        self._sessions: dict[str, _Session] = {}
        self._closing: list[_Session] = []

    @property
    def active(self) -> int:
        with self._lock:
            return len(self._sessions)

    def create(self) -> str:
        self.sweep()
        session_id = secrets.token_urlsafe(32)
        with self._lock:
            if len(self._sessions) >= self.settings.max_sessions:
                raise BusyError("The demo is full right now. Please try again in a few minutes.")
            folder = Path(tempfile.mkdtemp(dir=self._temporary.name))
            service = OpsPilotService(
                self.settings,
                Store(folder / "session.db"),
                retriever=self._retriever,
                slots=self._slots,
            )
            now = self._clock()
            self._sessions[_key(session_id)] = _Session(service, folder, now, now)
        return session_id

    def get(self, session_id: str | None) -> OpsPilotService:
        with self._lock:
            session = self._sessions.get(_key(session_id)) if session_id else None
            if session is None or self._expired(session):
                raise SessionError("This demo session has expired. Reload the page to start again.")
            session.last_seen = self._clock()
            return session.service

    def close(self, session_id: str) -> None:
        with self._lock:
            session = self._sessions.pop(_key(session_id), None)
            if session:
                self._closing.append(session)
        self.sweep()

    def sweep(self) -> None:
        """Drop expired sessions, then delete the data of those with no investigation running."""
        with self._lock:
            for key in [k for k, s in self._sessions.items() if self._expired(s)]:
                self._closing.append(self._sessions.pop(key))
            for session in self._closing:
                session.service.stop_all()
            finished = [s for s in self._closing if not s.service.running]
            self._closing = [s for s in self._closing if s.service.running]
        for session in finished:
            shutil.rmtree(session.folder, ignore_errors=True)

    def shutdown(self) -> None:
        with self._lock:
            for session in [*self._sessions.values(), *self._closing]:
                session.service.stop_all()
            self._sessions.clear()
            self._closing.clear()
        self._temporary.cleanup()

    def _expired(self, session: _Session) -> bool:
        now = self._clock()
        if now - session.created > self.settings.session_max_age_s:
            return True
        idle = now - session.last_seen > self.settings.session_idle_s
        return idle and not session.service.running


def _key(session_id: str) -> str:
    """Only a hash is kept, so a memory dump or log never contains a usable session ID."""
    return hashlib.sha256(session_id.encode()).hexdigest()


def _load_once() -> Callable[[], HybridRetriever]:
    """Build the runbook index on first use and share it between all sessions."""
    lock = threading.Lock()
    loaded: list[HybridRetriever] = []

    def get() -> HybridRetriever:
        with lock:
            if not loaded:
                loaded.append(HybridRetriever(LsaEmbedder()))
            return loaded[0]

    return get
