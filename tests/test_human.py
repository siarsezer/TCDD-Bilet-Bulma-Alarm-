import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.human import (
    bezier_path,
    human_delay,
    jittered_sleep,
    key_timings,
    mouse_path,
    scroll_chunks,
    target_point,
)

VIEWPORT = (1920, 1080)


# ---------------------------------------------------------------- beklemeler

def test_human_delay_stays_in_range():
    rng = random.Random(1)
    values = [human_delay(rng, 0.5, 0.9) for _ in range(2000)]
    assert min(values) >= 0.5 and max(values) <= 0.9
    assert len({round(v, 4) for v in values}) > 100  # sabit değil


def test_human_delay_degenerate_range():
    assert human_delay(random.Random(1), 0.5, 0.5) == 0.5


def test_jittered_sleep_never_below_base():
    rng = random.Random(2)
    values = [jittered_sleep(rng, 60, 0.3) for _ in range(2000)]
    assert min(values) >= 60 and max(values) <= 78
    assert max(values) - min(values) > 10


def test_jittered_sleep_zero_jitter_is_constant():
    assert jittered_sleep(random.Random(2), 60, 0) == 60


# ---------------------------------------------------------------- fare yolu

def test_target_point_inside_inner_box():
    rng = random.Random(3)
    for _ in range(500):
        x, y = target_point(rng, (100, 200, 300, 40))
        assert 160 <= x <= 340 and 208 <= y <= 232


def test_bezier_path_ends_exactly_at_target():
    for seed in range(50):
        path = bezier_path(random.Random(seed), (10, 10), (800, 450), VIEWPORT)
        assert path[-1][:2] == (800, 450)
        assert 8 <= len(path) <= 40
        assert all(d >= 8 for _, _, d in path)


def test_bezier_path_stays_in_viewport():
    for seed in range(50):
        path = bezier_path(random.Random(seed), (1915, 3), (5, 1075), VIEWPORT)
        assert all(0 <= x < 1920 and 0 <= y < 1080 for x, y, _ in path)


def test_bezier_path_is_curved_not_teleport():
    path = bezier_path(random.Random(4), (0, 0), (900, 0), VIEWPORT)
    steps = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip([(0, 0, 0)] + path, path)]
    assert max(steps) < 900 / 4  # tek sıçrama yok
    # Başta ve sonda adımlar ortadakinden kısa (yavaşlama)
    assert steps[0] < max(steps) and steps[-1] < max(steps)


def test_bezier_path_zero_distance():
    assert bezier_path(random.Random(5), (50, 50), (50, 50), VIEWPORT)[-1][:2] == (50, 50)


def test_paths_differ_between_runs_and_repeat_with_same_seed():
    a = bezier_path(random.Random(6), (0, 0), (700, 300), VIEWPORT)
    b = bezier_path(random.Random(7), (0, 0), (700, 300), VIEWPORT)
    assert a != b
    assert a == bezier_path(random.Random(6), (0, 0), (700, 300), VIEWPORT)


def test_mouse_path_always_ends_at_target_even_with_overshoot():
    lengths = set()
    for seed in range(200):
        path = mouse_path(random.Random(seed), (100, 100), (1500, 900), VIEWPORT)
        assert path[-1][:2] == (1500, 900)
        assert all(0 <= x < 1920 and 0 <= y < 1080 for x, y, _ in path)
        lengths.add(len(path) > 40)
    assert lengths == {True, False}  # bazı yollar hedefi aşıp düzeltiyor


# ---------------------------------------------------------------- klavye / kaydırma

def test_key_timings_one_per_char_and_bounded():
    text = "İstanbul(Söğütlüçeşme)"
    timings = key_timings(random.Random(8), text)
    assert len(timings) == len(text)
    assert all(0.04 <= hold <= 0.12 and 0.06 <= gap <= 0.67 for hold, gap in timings)
    assert len({round(gap, 3) for _, gap in timings}) > len(text) // 2


def test_scroll_chunks_sum_and_sign():
    rng = random.Random(9)
    for delta in (0, 50, 731, -1200):
        chunks = scroll_chunks(rng, delta)
        assert sum(chunks) == delta
        assert all(abs(c) <= 160 for c in chunks)
        assert all((c > 0) == (delta > 0) for c in chunks)
