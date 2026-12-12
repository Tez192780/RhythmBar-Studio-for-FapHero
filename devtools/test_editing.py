"""Mixed partial snapshots, note deltas, cache coherence, timing, save markers."""
import sys
import random
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rbar.doc import Doc
from rbar.model import Note, StatSegment, MediaClip
from rbar.timing import TimeMap, BpmSegment


class EditingTest(unittest.TestCase):
    def test_jump(self):
        d = Doc()
        p = d.project
        states = [p.to_dict()]
        d.edit('add', lambda: p.chart.add(Note(0)))
        states.append(p.to_dict())
        d.edit('stats', lambda: p.render.stat_segments.append(StatSegment(0, 250)), include_render=True)
        states.append(p.to_dict())
        d.jump_to_history(0)
        self.assertEqual(p.to_dict(), states[0])
        d.jump_to_history(2)
        d.mark_clean()
        d.add_notes('add', [Note(0, 'other'), Note(0, 'third')])
        states.append(p.to_dict())
        d.edit('clips', lambda: p.clips.append(MediaClip(path='a', duration_ms=400)), include_clips=True)
        states.append(p.to_dict())
        d.set_selection([p.chart.notes[1]])
        d.change_notes('move', lambda: setattr(p.chart.notes[1], 't', 300))
        states.append(p.to_dict())
        d.remove_notes('delete', p.chart.notes[::2])
        states.append(p.to_dict())
        for i in (0, 5, 3, 6, 1, 4, 2):
            d.jump_to_history(i)
            self.assertEqual(p.to_dict(), states[i])
            self.assertEqual(d.dirty, i != 2)
        d.undo()
        d.add_notes('branch', [Note(300)])
        self.assertTrue(d.dirty)
        self.assertFalse(d.can_redo())

    def test_dirty_and_cache(self):
        d = Doc()
        d.edit('noop', lambda: None)
        self.assertFalse(d.dirty)
        c = d.project.chart
        n = c.add(Note(0, dur=1000))
        d.begin()
        n.dur = 15000
        d.commit('tail')
        self.assertEqual(c.max_dur, 15000)
        d.undo()
        self.assertEqual(c.max_dur, 1000)
        self.assertFalse(d.dirty)
        d.touch('style')
        d.redo()
        d.undo()
        self.assertTrue(d.dirty)

    def test_many_interleaved_edits(self):
        rng = random.Random(81)
        d = Doc()
        p = d.project
        states = [p.to_dict()]
        for i in range(48):
            if i % 4 == 0:
                d.add_notes('bulk', [Note(rng.randrange(12), str(j)) for j in range(70)])
            elif i % 4 == 1:
                d.set_selection(rng.sample(p.chart.notes, 40))
                def move():
                    for n in d.selection:
                        n.t += 17
                d.change_notes('move', move)
            elif i % 4 == 2:
                d.edit('mixed', lambda: p.chart.add(Note(i, 'mixed')), include_theme=True)
            else:
                d.remove_notes('delete', rng.sample(p.chart.notes, 35))
            states.append(p.to_dict())
        for i in rng.sample(range(len(states)), len(states)):
            d.jump_to_history(i)
            self.assertEqual(p.to_dict(), states[i])

    def test_grid(self):
        tm = TimeMap()
        self.assertLessEqual(len(tm.grid_lines(0, 600000, 4, limit=3000)), 3000)
        self.assertEqual(len(tm.grid_lines(0, 600000, 4, limit=None)), 4801)
        tm.set_segments([BpmSegment(0,120), BpmSegment(1000,180), BpmSegment(4000,100)], 2000)
        self.assertAlmostEqual(tm.beat(2000), 0)
        self.assertAlmostEqual(tm.ms(0), 2000)
        for t in range(-2500, 6500, 123):
            self.assertAlmostEqual(tm.ms(tm.beat(t)), t)


if __name__ == '__main__':
    unittest.main()
