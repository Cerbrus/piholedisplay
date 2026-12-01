import io
import json
import random
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from PIL import Image

from piholedisplay import screen
from piholedisplay.app import FALLBACK_PHRASE, SNAPSHOT_SCALE, App, Signals, pick_phrase
from piholedisplay.canvas import HEIGHT, WIDTH
from piholedisplay.config import PiholeConfig, load_config
from piholedisplay.demo import demo_pihole, demo_system
from piholedisplay.pihole import PiholeError

ROOT = Path(__file__).parent.parent
START = datetime(2026, 11, 27, 12, 0)


class Clock:
    def __init__(self):
        self.now = START

    def __call__(self):
        return self.now


class FakeSignals:
    def __init__(self, clock, rounds, redraws=(), wake_after=None):
        self.clock = clock
        self.rounds = rounds
        self.redraws = list(redraws)
        self.wake_after = wake_after
        self.waits = []

    @property
    def stopping(self):
        return self.rounds <= 0

    def take_redraw(self):
        return self.redraws.pop(0) if self.redraws else False

    def wait(self, seconds):
        self.waits.append(seconds)
        self.clock.now += timedelta(seconds=min(seconds, self.wake_after or seconds))
        self.rounds -= 1


class Display:
    def __init__(self):
        self.shown = 0

    def show(self, canvas, inverted):
        self.shown += 1
        self.canvas = canvas


class Client:
    def __init__(self, results):
        self.results = list(results)
        self.closed = False

    def fetch(self, now):
        result = self.results.pop(0) if len(self.results) > 1 else self.results[0]
        if isinstance(result, Exception):
            raise result
        return result

    def close(self):
        self.closed = True


class Server:
    def __init__(self, port, produce):
        self.port = port
        self.produce = produce
        self.closed = False

    def close(self):
        self.closed = True


@pytest.fixture
def config_dir(tmp_path):
    (tmp_path / 'config.json').write_text((ROOT / 'config.json').read_text())
    return tmp_path


def run(config_dir, results, rounds, redraws=(), wake_after=None, system=None, **options):
    clock = Clock()
    frames = []
    client = Client(results)
    app = App(
        config_dir,
        Display(),
        client_factory=options.pop('client_factory', lambda *_: client),
        system_reader=lambda: system or demo_system(),
        server_factory=Server,
        clock=clock,
        signals=FakeSignals(clock, rounds, redraws, wake_after),
        rng=random.Random(1),
        **options,
    )
    show = app._show
    app._show = lambda frame: (frames.append(frame), show(frame))
    app.run()
    return app, client, frames


def test_renders_every_interval_and_alternates(config_dir):
    app, client, frames = run(config_dir, [demo_pihole()], rounds=3)

    assert [frame.refreshed for frame in frames] == [START + timedelta(minutes=30 * index) for index in range(3)]
    assert [frame.alternate for frame in frames] == [False, True, False]
    assert all(frame.overlay is None for frame in frames)
    assert app.signals.waits == [1800, 1800, 1800]


def test_stop_draws_the_stopped_frame_and_logs_out(config_dir):
    app, client, frames = run(config_dir, [demo_pihole()], rounds=1)

    assert app.display.shown == len(frames) + 1
    assert client.closed


def test_failure_shows_no_data_once_and_retries_every_minute(config_dir):
    app, client, frames = run(config_dir, [demo_pihole(), PiholeError('down')], rounds=4)

    assert [frame.overlay.title if frame.overlay else None for frame in frames] == [None, 'No data']
    assert frames[1].overlay.detail == 'since 12:00'
    assert frames[1].pihole == demo_pihole()
    assert app.signals.waits == [1800, 60, 60, 60]


def test_recovery_redraws_without_waiting_for_the_interval(config_dir):
    app, client, frames = run(config_dir, [PiholeError('down'), demo_pihole()], rounds=2)

    assert [frame.overlay.title if frame.overlay else None for frame in frames] == ['No data', None]
    assert frames[0].pihole is None
    assert frames[1].refreshed == START + timedelta(seconds=60)


def overlays(frames):
    return [frame.overlay.title if frame.overlay else None for frame in frames]


def test_shows_starting_until_pihole_has_loaded_its_history(config_dir):
    loading = demo_pihole(uptime_seconds=120, loading=True)
    app, client, frames = run(config_dir, [loading, loading, demo_pihole()], rounds=3)

    assert overlays(frames) == ['Starting', None]
    assert frames[0].overlay.detail == 'since 11:58'
    assert frames[0].pihole is None
    assert frames[1].refreshed == START + timedelta(seconds=120)
    assert app.signals.waits == [60, 60, 1800]


def test_stops_waiting_for_the_history_ten_minutes_after_pihole_started(config_dir):
    results = [demo_pihole(uptime_seconds=590, loading=True), demo_pihole(uptime_seconds=650, loading=True)]

    app, client, frames = run(config_dir, results, rounds=2)

    assert overlays(frames) == ['Starting', None]
    assert frames[1].pihole.uptime_seconds == 650


def test_a_ready_frame_soon_after_pihole_started_waits_the_full_interval(config_dir):
    app, client, frames = run(config_dir, [demo_pihole(uptime_seconds=200)], rounds=2)

    assert [frame.refreshed for frame in frames] == [START, START + timedelta(minutes=30)]
    assert app.signals.waits == [1800, 1800]


def test_shows_starting_while_pihole_is_unreachable_right_after_boot(config_dir):
    results = [PiholeError('refused'), demo_pihole(uptime_seconds=60, loading=True), demo_pihole()]

    app, client, frames = run(config_dir, results, rounds=3, system=demo_system(uptime_seconds=120))

    assert overlays(frames) == ['Starting', None]
    assert frames[0].overlay.detail == 'since 11:58'
    assert app.signals.waits == [60, 60, 1800]


def test_shows_no_data_when_pihole_stays_unreachable_after_boot(config_dir):
    app, client, frames = run(config_dir, [PiholeError('refused')], rounds=1, system=demo_system(uptime_seconds=600))

    assert overlays(frames) == ['No data']


def test_redraw_request_draws_without_waiting_for_the_interval(config_dir):
    app, client, frames = run(config_dir, [demo_pihole()], rounds=2, redraws=[False, True], wake_after=100)

    assert [frame.refreshed for frame in frames] == [START, START + timedelta(seconds=100)]
    assert all(frame.overlay is None for frame in frames)


def test_signals_keep_a_redraw_request_until_it_is_taken():
    signals = Signals()

    signals.request_redraw()
    signals.wait(60)

    assert signals.take_redraw()
    assert not signals.take_redraw()
    assert not signals.stopping

    signals.stop()
    signals.wait(60)

    assert signals.stopping


def test_blocking_off_shows_until_or_since(config_dir):
    timed = demo_pihole(blocking=False, blocking_until=START + timedelta(minutes=15))
    untimed = demo_pihole(blocking=False)

    assert run(config_dir, [timed], rounds=1)[2][0].overlay.detail == 'until 12:15'
    assert run(config_dir, [untimed], rounds=1)[2][0].overlay.detail == 'since 12:00'


def test_once_renders_a_single_frame_without_the_stopped_frame(config_dir):
    app, client, frames = run(config_dir, [demo_pihole()], rounds=5, once=True)

    assert app.display.shown == 1
    assert client.closed


def test_zero_interval_renders_once(config_dir):
    (config_dir / 'config.local.json').write_text(json.dumps({'interval_minutes': 0}))

    app, client, frames = run(config_dir, [demo_pihole()], rounds=5)

    assert app.display.shown == 1


def test_local_config_overrides_nested_values(config_dir):
    (config_dir / 'config.local.json').write_text(json.dumps({'http': {'port': 9000}, 'draw_inverted': False}))

    config = load_config(config_dir)

    assert config.http_port == 9000
    assert config.http_max_age_seconds == 120
    assert not config.draw_inverted
    assert config.interval_minutes == 30
    assert config.piholes == (PiholeConfig('http://localhost/api', '/etc/pihole/cli_pw'),)


def test_local_config_replaces_the_list_of_piholes(config_dir):
    (config_dir / 'config.local.json').write_text(json.dumps(TWO_PIHOLES))

    assert load_config(config_dir).piholes == (
        PiholeConfig('http://one/api', password='app-password'),
        PiholeConfig('http://localhost/api', '/etc/pihole/cli_pw'),
    )


TWO_PIHOLES = {
    'piholes': [
        {'api_url': 'http://one/api', 'password': 'app-password'},
        {'api_url': 'http://localhost/api', 'password_file': '/etc/pihole/cli_pw'},
    ]
}


def run_two(config_dir, first, second, rounds=1, **options):
    (config_dir / 'config.local.json').write_text(json.dumps(TWO_PIHOLES))
    clients = {'http://one/api': Client(first), 'http://localhost/api': Client(second)}
    created = []

    def factory(api_url, password_file, password):
        created.append((api_url, password_file, password))
        return clients[api_url]

    app, _, frames = run(config_dir, [], rounds, client_factory=factory, **options)
    return app, created, clients, frames


def test_every_pihole_gets_its_own_client_with_its_password(config_dir):
    app, created, clients, frames = run_two(config_dir, [demo_pihole()], [demo_pihole()])

    assert created == [('http://one/api', None, 'app-password'), ('http://localhost/api', '/etc/pihole/cli_pw', None)]
    assert all(client.closed for client in clients.values())


def test_the_numbers_of_all_piholes_are_summed(config_dir):
    app, created, clients, frames = run_two(config_dir, [demo_pihole()], [demo_pihole(blocked=100, total=1000)])

    assert frames[0].pihole.total == demo_pihole().total + 1000
    assert frames[0].piholes == (True, True)
    assert frames[0].overlay is None


def test_one_pihole_down_shows_the_others_and_the_gap(config_dir):
    app, created, clients, frames = run_two(config_dir, [PiholeError('down')], [demo_pihole()])

    assert frames[0].overlay is None
    assert frames[0].pihole == demo_pihole()
    assert frames[0].piholes == (False, True)


def test_a_pihole_coming_back_redraws_without_waiting_for_the_interval(config_dir):
    app, created, clients, frames = run_two(config_dir, [PiholeError('down'), demo_pihole()], [demo_pihole()], rounds=2)

    assert [frame.piholes for frame in frames] == [(False, True), (True, True)]
    assert frames[1].refreshed == START + timedelta(seconds=60)
    assert app.signals.waits == [60, 1800]


def test_a_starting_pihole_is_left_out_until_its_history_is_in(config_dir):
    loading = demo_pihole(uptime_seconds=120, loading=True, total=5)

    app, created, clients, frames = run_two(config_dir, [demo_pihole()], [loading])

    assert frames[0].pihole == demo_pihole()
    assert frames[0].piholes == (True, False)


def test_a_pihole_reloading_after_an_ftl_restart_keeps_its_last_numbers(config_dir):
    reloading = demo_pihole(uptime_seconds=30, loading=True, total=5)

    app, created, clients, frames = run_two(config_dir, [demo_pihole()], [demo_pihole(total=1000), reloading], rounds=2)

    assert [frame.piholes for frame in frames] == [(True, True), (True, True)]
    assert frames[1].pihole.total == demo_pihole().total + 1000
    assert app.signals.waits == [1800, 1800]


def test_a_pihole_that_stopped_answering_does_not_keep_its_last_numbers(config_dir):
    reloading = demo_pihole(uptime_seconds=30, loading=True, total=5)
    second = [demo_pihole(total=1000), PiholeError('refused'), reloading]

    app, created, clients, frames = run_two(config_dir, [demo_pihole()], second, rounds=3)

    assert [frame.piholes for frame in frames] == [(True, True), (True, False)]
    assert frames[1].pihole == demo_pihole()
    assert app.signals.waits == [1800, 60, 60]


def test_starting_shows_only_while_no_pihole_is_ready(config_dir):
    loading = demo_pihole(uptime_seconds=120, loading=True)

    app, created, clients, frames = run_two(config_dir, [PiholeError('down')], [loading])

    assert overlays(frames) == ['Starting']
    assert frames[0].overlay.detail == 'since 11:58'


def test_no_data_shows_only_when_no_pihole_answers(config_dir):
    app, created, clients, frames = run_two(config_dir, [PiholeError('down')], [PiholeError('down')])

    assert overlays(frames) == ['No data']
    assert frames[0].piholes == (False, False)


def test_a_pihole_removed_from_the_config_is_logged_out(config_dir):
    app, created, clients, frames = run_two(config_dir, [demo_pihole()], [demo_pihole()], once=True)
    for client in clients.values():
        client.closed = False
    (config_dir / 'config.local.json').write_text(json.dumps({'piholes': TWO_PIHOLES['piholes'][1:]}))
    app.config = load_config(config_dir)

    app._fetch(app.clock())

    assert clients['http://one/api'].closed
    assert not clients['http://localhost/api'].closed
    assert len(created) == 2


def test_shipped_phrases_are_unique_and_fit_a_six_digit_count():
    phrases = load_config(ROOT).phrases

    assert len(set(phrases)) == len(phrases)
    assert all(pick_phrase([phrase], 12431) == phrase for phrase in phrases)
    assert len([phrase for phrase in phrases if pick_phrase([phrase], 123456) == phrase]) >= 40


def test_pick_phrase_falls_back_when_nothing_fits():
    assert pick_phrase(['Defenestrated with prejudice'], 12431) == FALLBACK_PHRASE
    assert pick_phrase([], 12431) == FALLBACK_PHRASE


def test_serves_the_screen_on_the_configured_port_until_it_stops(config_dir):
    app, client, frames = run(config_dir, [demo_pihole()], rounds=2)

    assert app.server.port == 8081
    assert app.server.produce == app.png
    assert app.server.closed


def test_port_zero_serves_nothing(config_dir):
    (config_dir / 'config.local.json').write_text(json.dumps({'http': {'port': 0}}))

    app, client, frames = run(config_dir, [demo_pihole()], rounds=2)

    assert app.server is None


def test_changed_port_moves_the_server(config_dir):
    app, client, frames = run(config_dir, [demo_pihole()], rounds=1)
    first = app.server
    (config_dir / 'config.local.json').write_text(json.dumps({'http': {'port': 8082}}))
    app.config = load_config(config_dir)

    app._serve()

    assert first.closed
    assert app.server.port == 8082


def test_corner_padding_applies_to_the_panel_and_not_to_the_png(config_dir):
    (config_dir / 'config.local.json').write_text(json.dumps({'corner_padding': 6}))
    box = (screen.STAMP_RIGHT - 6, screen.FOOTER_Y, WIDTH, HEIGHT)

    app, client, frames = run(config_dir, [demo_pihole()], rounds=1)

    assert app.display.canvas.black.crop(box).getextrema() == (255, 255)
    with Image.open(io.BytesIO(app.png())) as image:
        assert image.crop(tuple(SNAPSHOT_SCALE * edge for edge in box)).getextrema() != ((255, 255), (255, 255), (255, 255))


def test_png_is_a_fresh_frame_at_four_times_the_panel_size(config_dir):
    app, client, frames = run(config_dir, [demo_pihole(), demo_pihole(clients=99)], rounds=1)
    app.clock.now += timedelta(minutes=7)

    with Image.open(io.BytesIO(app.png())) as image:
        assert image.size == (WIDTH * SNAPSHOT_SCALE, HEIGHT * SNAPSHOT_SCALE)
    assert app.stats.clients == 99
    assert app.refreshes == 1


def test_png_is_rendered_again_only_after_the_maximum_age(config_dir):
    app, client, frames = run(config_dir, [demo_pihole()], rounds=1)

    first = app.png()
    app.clock.now += timedelta(seconds=119)
    second = app.png()
    app.clock.now += timedelta(seconds=1)
    third = app.png()

    assert second is first
    assert third is not first
    assert app.snapshots == 2


def test_png_is_rendered_again_at_once_on_refresh(config_dir):
    app, client, frames = run(config_dir, [demo_pihole()], rounds=1)

    first = app.png()
    second = app.png(refresh=True)

    assert second is not first
    assert app.png() is second
    assert app.snapshots == 2


def test_png_shows_no_data_while_pihole_is_down(config_dir):
    app, client, frames = run(config_dir, [demo_pihole(), PiholeError('down')], rounds=1)

    app.png()

    assert app._frame(app.clock(), [None], False)[1].overlay.title == 'No data'
    assert app.stats == demo_pihole()


def test_signals_default_to_real_ones(config_dir):
    assert isinstance(App(config_dir, Display()).signals, Signals)
