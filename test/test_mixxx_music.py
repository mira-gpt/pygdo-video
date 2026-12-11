import threading
import unittest

from gdo.video.Duck3DWorker import foot_morph, mixxx_choreography, staff_ledger_steps, staff_pitch
from gdo.video.MixxxMusic import DeckClock, MusicAnalysis, MixxxMusic


class MixxxMusicTest(unittest.TestCase):
    def setUp(self):
        self.analysis = MusicAnalysis.parse({
            'version': 1,
            'visuals': {'start_us': 0, 'step_us': 500_000, 'frames': [[0, 0, 0], [255, 0, 0]]},
            'bar_grid': {'beats_per_bar': 4, 'beat_timestamps_us': [0, 500_000, 1_000_000]},
            'notes': [{'midi_note': 71, 'start_s': .25, 'end_s': .75}],
        })

    def test_interpolates_bands_and_times_staff_notes(self):
        self.assertEqual(self.analysis.levels(250_000), (.5, 0., 0.))
        self.assertEqual(self.analysis.levels(1_000_000), (0., 0., 0.))
        self.assertEqual(self.analysis.score(240_000), [])
        self.assertEqual(self.analysis.score(250_000), [(71, 1, True)])
        self.assertFalse(self.analysis.score(750_000)[0][2])
        self.assertEqual(self.analysis.score(3_000_000), [])

    def test_transport_advances_at_rate_and_does_not_count_beats_on_seek(self):
        clock = MixxxMusic.__new__(MixxxMusic)
        clock.lock = threading.Lock()
        clock.last = None
        clock.sequence = 0
        clock.kind = 'unknown'
        clock.decks = (DeckClock((1, '/song.wav'), 400_000, 2, 1., self.analysis, 10., 2_000_000),)
        self.assertEqual(clock.snapshot(10)['music_grid'][0], 0)
        self.assertEqual(clock.snapshot(10.075)['beat'], 1)
        self.assertEqual(clock.snapshot(10.075)['music_grid'][0], 1)
        clock.decks = (DeckClock((1, '/song.wav'), 1_100_000, 1, 1., self.analysis, 10.1, 2_000_000),)
        self.assertEqual(clock.snapshot(10.1)['beat'], 1)
        self.assertIsNone(clock.snapshot(11.5))

    def test_staff_pitch_accidentals_and_ledgers(self):
        self.assertEqual(staff_pitch(71), (0, False))
        self.assertEqual(staff_pitch(73), (1, True))
        self.assertEqual(staff_pitch(60), (-6, False))
        self.assertEqual(tuple(staff_ledger_steps(-10)), (-6, -8, -10))

    def test_feet_snap_up_and_morph_down(self):
        for beat, foot in ((0, 0), (1, 1)):
            *_, feet = mixxx_choreography((beat, 0., 4), (1., 0., 0.))
            self.assertGreater(feet[foot], .08)
            self.assertEqual(feet[1 - foot], 0)
        self.assertEqual(foot_morph(0., .09, 0.), .09)
        self.assertGreater(foot_morph(.09, 0., .03), 0.)
        self.assertLess(foot_morph(.09, 0., .03), .09)
        self.assertEqual(foot_morph(.09, 0., 1.), 0.)
