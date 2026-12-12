"""Run reproducible core benchmarks. --full includes large PCM buffers and real 1080p FFmpeg."""
import argparse
import gc
import hashlib
import os
from pathlib import Path
import statistics
import sys
import tempfile
import time
import tracemalloc

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
parser.add_argument('--full', action='store_true')
args = parser.parse_args()
sys.path.insert(0, str(args.root))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication
import numpy as np
from rbar.demo import make_demo_project
from rbar.doc import Doc
from rbar.model import Note, MediaClip, EffectCue, StatSegment
from rbar.render import BarRenderer
from rbar.exporter import render_frame_image, export_video
from rbar import audio


def timed(fn, count=20):
    fn()
    samples = []
    for _ in range(count):
        start = time.perf_counter_ns()
        fn()
        samples.append((time.perf_counter_ns()-start)/1e6)
    return f'{statistics.median(samples):.4f}/{np.percentile(samples, 95):.4f} ms'


def chart_case(count):
    d = Doc()
    p = d.project
    p.chart.add_many([Note(i*100.) for i in range(count)])
    p.render.stat_segments = [StatSegment(0, count*100)]
    renderer = BarRenderer(p)
    print(count, 'stats median/p95', timed(lambda: renderer.stats(count*40), 100))
    d.undo_stack.limit = 3
    def insert():
        n = Note(count*50+len(p.chart)*.001)
        if hasattr(d, 'add_notes'):
            d.add_notes('insert', [n])
        else:
            d.edit('insert', lambda: p.chart.add(n))
    print(count, 'insert median/p95', timed(insert))
    gc.collect()
    tracemalloc.start()
    insert()
    print(count, 'insert retained/peak KiB', tuple(round(v/1024,1) for v in tracemalloc.get_traced_memory()))
    tracemalloc.stop()
    p.clips = [MediaClip(path='a', offset_ms=i*1000, duration_ms=1000) for i in range(100)]
    p.effects = [EffectCue(i*100) for i in range(1000)]
    p.sort_effects()
    print('100 clips / 1000 FX', timed(lambda: (p.audio_clips, renderer._active_effects(50000))))


def visual_case():
    p = make_demo_project(bars=16)
    p.render.progress_bar = p.render.beat_counter = True
    p.effects = [EffectCue(1000)]
    for ms in (100, 1000, 1150, 2500, 5000):
        img = render_frame_image(p, ms, 1280, 120, 2)
        print(ms, hashlib.sha256(img.constBits()).hexdigest()[:20])
    if args.full:
        p.export.width, p.export.height = 1920, 1080
        p.export.supersample = 1
        p.export.range_mode, p.export.t_end = 'custom', 1000
        p.export.fmt = 'mov_qtrle'
        with tempfile.TemporaryDirectory() as root:
            for fps in (30, 60):
                p.export.fps = fps
                start = time.perf_counter()
                result = export_video(p, str(Path(root) / 'benchmark.mov'))
                print('1080p', fps, 'frames', result.frames, 'throughput', round(result.frames/(time.perf_counter()-start), 1))


def audio_case(minutes):
    # Synthetic single-source audio; count the source separately from new allocations.
    data = np.zeros((48000*60*minutes, 2), np.float32)
    gc.collect()
    tracemalloc.start()
    start = time.perf_counter()
    mix, _, _ = audio.mix_clips([('one', 0, data)], len(data), {}, 30000, is_cancelled=lambda: False)
    pcm = audio.resample_pcm(mix, 1)
    print('audio', minutes, 'min, input MiB', round(data.nbytes/2**20, 1), 'extra peak MiB',
          round(tracemalloc.get_traced_memory()[1]/2**20, 1), 'seconds', round(time.perf_counter()-start, 2))
    assert np.shares_memory(data, mix) and len(pcm) == len(data)
    tracemalloc.stop()


if __name__ == '__main__':
    app = QApplication([])
    for n in (1000, 10000, 50000):
        chart_case(n)
    visual_case()
    if args.full and hasattr(audio, 'mix_clips'):
        for m in (5, 30):
            audio_case(m)
