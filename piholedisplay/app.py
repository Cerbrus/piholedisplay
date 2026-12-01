import io
import logging
import random
import threading
from dataclasses import replace
from datetime import datetime, timedelta

from .config import load_config
from .model import Frame, Overlay
from .pihole import PiholeClient, PiholeError, combine
from .screen import phrase_fits, render
from .system import read_system
from .web import FrameServer

log = logging.getLogger(__name__)

FALLBACK_PHRASE = 'Blocked'
SETTLE_SECONDS = 600
SNAPSHOT_SCALE = 4
READY, STARTING, DOWN = 'ready', 'starting', 'down'


def is_ready(stats):
    return not (stats.loading and stats.uptime_seconds < SETTLE_SECONDS)


def pick_phrase(phrases, blocked, rng=random):
    fitting = [phrase for phrase in phrases if phrase_fits(blocked, phrase)]
    return rng.choice(fitting) if fitting else FALLBACK_PHRASE


class Signals:
    def __init__(self):
        self.stopping = False
        self.redraw = False
        self.wake = threading.Event()

    def stop(self, *_):
        self.stopping = True
        self.wake.set()

    def request_redraw(self, *_):
        self.redraw = True
        self.wake.set()

    def take_redraw(self):
        requested, self.redraw = self.redraw, False
        return requested

    def wait(self, seconds):
        self.wake.wait(seconds)
        self.wake.clear()


class App:
    def __init__(
        self,
        config_dir,
        display,
        once=False,
        client_factory=PiholeClient,
        system_reader=read_system,
        server_factory=FrameServer,
        clock=datetime.now,
        signals=None,
        rng=random,
    ):
        self.config_dir = config_dir
        self.display = display
        self.once = once
        self.client_factory = client_factory
        self.system_reader = system_reader
        self.server_factory = server_factory
        self.clock = clock
        self.signals = signals or Signals()
        self.rng = rng
        self.clients = {}
        self.last_ready = {}
        self.stats = None
        self.answered = False
        self.last_success = None
        self.blocking_off_since = None
        self.refreshes = 0
        self.frame = None
        self.config = None
        self.lock = threading.Lock()
        self.server = None
        self.snapshot = None
        self.snapshot_taken = None
        self.snapshots = 0

    def run(self):
        next_render = None
        was_state = None
        self.last_success = self.clock()
        try:
            while not self.signals.stopping:
                self.config = load_config(self.config_dir)
                logging.getLogger().setLevel(self.config.log_level)
                now = self.clock()
                with self.lock:
                    status, frame = self._frame(now, self._fetch(now), bool(self.refreshes % 2))
                    requested = self.signals.take_redraw()
                    state = (status, frame.piholes)
                    due = next_render is None or now >= next_render or state != was_state or requested
                    if due:
                        next_render = now + timedelta(minutes=self.config.interval_minutes)
                if due:
                    self._show(frame)
                was_state = state
                if self.once or self.config.interval_minutes <= 0:
                    return
                self._serve()
                wait = (next_render - self.clock()).total_seconds()
                if status != READY or not all(frame.piholes):
                    wait = min(wait, self.config.retry_seconds)
                self.signals.wait(max(wait, 1))
        finally:
            self._shutdown()

    def _status(self, now, results, system):
        fetched = [stats for stats in results if stats]
        ready = [stats for stats in fetched if is_ready(stats)]
        if fetched:
            self.last_success = now
            self.answered = True
        if ready:
            self.stats = combine(ready)
            if self.stats.blocking:
                self.blocking_off_since = None
            elif not self.blocking_off_since:
                self.blocking_off_since = now
            return READY, None
        if fetched:
            return STARTING, fetched[0].uptime_seconds
        uptime = system.uptime_seconds
        booting = not self.answered and uptime is not None and uptime < SETTLE_SECONDS
        return (STARTING, uptime) if booting else (DOWN, None)

    def _sync_clients(self):
        for instance in [instance for instance in self.clients if instance not in self.config.piholes]:
            self.clients.pop(instance).close()
            self.last_ready.pop(instance, None)
        for instance in self.config.piholes:
            if instance not in self.clients:
                self.clients[instance] = self.client_factory(instance.api_url, instance.password_file, instance.password)

    def _fetch(self, now):
        self._sync_clients()
        results = []
        for instance in self.config.piholes:
            try:
                stats = self.clients[instance].fetch(now)
            except PiholeError as error:
                log.error('No data from %s: %s', instance.api_url, error)
                self.last_ready.pop(instance, None)
                results.append(None)
                continue
            if is_ready(stats):
                self.last_ready[instance] = stats
            results.append(self.last_ready.get(instance, stats))
        return results

    def _overlay(self, status, now, uptime):
        if status == STARTING:
            return Overlay('power', 'Starting', f'since {now - timedelta(seconds=uptime):%H:%M}')
        if status == DOWN:
            return Overlay('warning', 'No data', f'since {self.last_success:%H:%M}')
        if not self.stats.blocking:
            until = self.stats.blocking_until
            detail = f'until {until:%H:%M}' if until else f'since {self.blocking_off_since:%H:%M}'
            return Overlay('shield', 'Blocking off', detail)
        return None

    def _frame(self, now, results, alternate):
        system = self.system_reader()
        status, uptime = self._status(now, results, system)
        pihole = None if status == STARTING else self.stats
        return status, Frame(
            system=system,
            refreshed=now,
            pihole=pihole,
            phrase=pick_phrase(self.config.phrases, pihole.blocked, self.rng) if pihole else FALLBACK_PHRASE,
            alternate=alternate,
            overlay=self._overlay(status, now, uptime),
            piholes=tuple(bool(stats) and is_ready(stats) for stats in results),
        )

    def _show(self, frame):
        self.display.show(render(frame, self.config.corner_padding), self.config.draw_inverted)
        self.frame = frame
        self.refreshes += 1
        log.info('Rendered at %s', frame.refreshed.strftime('%H:%M:%S'))

    def png(self, refresh=False):
        with self.lock:
            now = self.clock()
            if refresh or not self.snapshot or (now - self.snapshot_taken).total_seconds() >= self.config.http_max_age_seconds:
                _, frame = self._frame(now, self._fetch(now), bool(self.snapshots % 2))
                buffer = io.BytesIO()
                render(frame).to_rgb(SNAPSHOT_SCALE).save(buffer, 'PNG')
                self.snapshot = buffer.getvalue()
                self.snapshot_taken = now
                self.snapshots += 1
            return self.snapshot

    def _serve(self):
        port = self.config.http_port
        if self.server and self.server.port != port:
            self.server.close()
            self.server = None
        if port and not self.server:
            try:
                self.server = self.server_factory(port, self.png)
            except OSError as error:
                log.error('Cannot serve the screen on port %s: %s', port, error)

    def _shutdown(self):
        if self.server:
            self.server.close()
        if self.frame and not self.once and self.config.interval_minutes > 0:
            stopped = Overlay('pause', 'Stopped', self.clock().strftime('%d-%m %H:%M'))
            try:
                canvas = render(replace(self.frame, overlay=stopped), self.config.corner_padding)
                self.display.show(canvas, self.config.draw_inverted)
            except Exception:
                log.exception('Could not draw the stopped frame')
        for client in self.clients.values():
            client.close()
