"""Optional synthetic test: no desktop or microphone is captured."""
import importlib.util
import json
import os
import select
import subprocess
import sys
import unittest
from pathlib import Path
import time
from unittest.mock import MagicMock, patch


class DuckFrameTransportTest(unittest.TestCase):
    def test_round_trip_preserves_pixels_and_alpha(self):
        from gdo.video.DuckFrame import FRAME_BYTES, decode_frame, encode_frame
        rgba = bytes((0, 0, 0, 0, 255, 207, 40, 255, 190, 60, 30, 128)) * (FRAME_BYTES // 12)
        self.assertEqual(rgba, decode_frame(encode_frame(rgba)))

    def test_invalid_or_overlong_data_is_rejected(self):
        import base64
        import zlib
        from gdo.video.DuckFrame import FRAME_BYTES, decode_frame
        for data in (b'junk', zlib.compress(b'\0' * (FRAME_BYTES + 1)), zlib.compress(b'\0' * FRAME_BYTES) + b'extra'):
            with self.subTest(length=len(data)), self.assertRaises(ValueError):
                decode_frame(base64.b64encode(data).decode('ascii'))


class GothMotionTest(unittest.TestCase):
    def test_xmas_is_registered_and_accepted_by_source(self):
        import threading
        from gdo.mira.GDT_MiraMood import ANIMATIONS
        from gdo.video.Duck3DSource import Duck3DSource

        self.assertIn('xmas', ANIMATIONS)
        self.assertNotIn('christmas', ANIMATIONS)
        source = Duck3DSource.__new__(Duck3DSource)
        source.mode = 'idle'
        source.music_beat = None
        source.mixxx_music = None
        source.lock = threading.Lock()
        source.process = MagicMock()
        source.update(mode='xmas')
        self.assertEqual('xmas', source.mode)
        source.process.stdin.write.assert_called_once_with(b'{"mode": "xmas"}\n')

    def test_christmas_hop_hat_and_snow_recycle(self):
        from gdo.video.Duck3DWorker import christmas_motion, christmas_snow
        self.assertEqual(0, christmas_motion(4)[1])
        self.assertGreater(christmas_motion(5.5)[1], 0)
        self.assertGreater(christmas_motion(6.0)[2], 0)
        self.assertEqual(0, christmas_motion(9)[2])
        _, z0 = christmas_snow(0, 0)
        _, z1 = christmas_snow(0, 1)
        self.assertLess(z1, z0)
        self.assertAlmostEqual(z0, christmas_snow(0, 6.25)[1])

    def test_christmas_bells_wiggle_only_occasionally(self):
        from gdo.video.Duck3DWorker import christmas_bell_motion
        self.assertEqual(0, christmas_bell_motion(0, 0))
        self.assertEqual(0, christmas_bell_motion(6, 0))
        self.assertGreater(abs(christmas_bell_motion(3.5, 0)), 1)
        self.assertAlmostEqual(christmas_bell_motion(3.5, 0), christmas_bell_motion(12.5, 0))

    def test_music_steps_alternate_and_ignore_fast_subdivisions(self):
        from gdo.video.Duck3DWorker import MusicSteps
        steps = MusicSteps()
        self.assertEqual(0, steps.lift(0, 0))
        steps.onset(1.0)
        self.assertGreater(steps.lift(0, 1.1), 0)
        self.assertEqual(0, steps.lift(1, 1.1))
        steps.onset(1.15)
        self.assertEqual(0, steps.step)
        steps.onset(1.5)
        self.assertEqual(1, steps.step)
        self.assertGreater(steps.lift(1, 1.6), 0)
        self.assertEqual(0, steps.lift(0, 1.6))
        self.assertEqual(0, steps.lift(1, 2.0))

    def test_music_steps_choose_side_and_cycle_unknown(self):
        from gdo.video.Duck3DWorker import MusicSteps
        steps = MusicSteps()
        steps.onset(1, 'bass')
        self.assertEqual(0, steps.step % 2)
        steps.onset(1.5, 'snare')
        self.assertEqual(1, steps.step % 2)
        steps.onset(2, 'unknown')
        self.assertEqual(0, steps.step % 2)
        steps.onset(2.5, 'unknown')
        self.assertEqual(1, steps.step % 2)

    def test_fast_bass_taps_retrigger_left_foot(self):
        from gdo.video.Duck3DWorker import MusicSteps
        steps = MusicSteps()
        for now in (1.0, 1.12, 1.24):
            steps.onset(now, 'bass')
            self.assertEqual(now, steps.last)
            self.assertGreater(steps.lift(0, now + .04), 0)
            self.assertEqual(0, steps.lift(1, now + .04))
        self.assertEqual(0, steps.lift(0, 1.35))

    def test_music_morph_responds_to_alternating_beats(self):
        from gdo.video.Duck3DWorker import music_pose
        self.assertEqual((0, 0, 0, 1), music_pose(0, 1))
        pitch, roll, height, scale = music_pose(1, 1)
        self.assertGreater(pitch, 0)
        self.assertGreater(roll, 0)
        self.assertGreater(height, 0)
        self.assertLess(scale, 1)
        self.assertEqual(-roll, music_pose(1, 2)[1])

    def test_music_pose_eases_gradually_at_consistent_speed(self):
        from gdo.video.Duck3DWorker import music_pose, music_smooth
        rest, target = music_pose(0, 0), music_pose(1, 1)
        first = music_smooth(rest, target, .1)
        self.assertGreater(first[0], 0)
        self.assertLess(first[0], target[0])
        whole = music_smooth(rest, target, .2)
        twice = music_smooth(first, target, .1)
        self.assertAlmostEqual(whole[0], twice[0])

    def test_music_sways_smoothly_without_beats(self):
        from gdo.video.Duck3DWorker import music_sway
        self.assertEqual((0, 0), music_sway(0))
        pitch, roll = music_sway(.5)
        self.assertGreater(pitch, 0)
        self.assertGreater(roll, 0)
        self.assertLessEqual(abs(roll), 2)

    def test_shower_water_falls_and_recycles(self):
        from gdo.video.Duck3DWorker import shower_drop
        x, first, _ = shower_drop(0, 0)
        self.assertEqual(x, shower_drop(0, .5)[0])
        self.assertLess(shower_drop(0, .5)[1], first)
        self.assertAlmostEqual(first, shower_drop(0, 1 / .75)[1])

    def test_shower_water_rises_slowly_and_has_a_limit(self):
        from gdo.video.Duck3DWorker import shower_water_height
        self.assertEqual(0, shower_water_height(0))
        self.assertAlmostEqual(.45, shower_water_height(30))
        self.assertEqual(1.35, shower_water_height(1000))

    def test_shower_head_lifts_shakes_and_returns(self):
        from gdo.video.Duck3DWorker import shower_head_motion
        self.assertEqual((0.0, 0.0), shower_head_motion(2))
        self.assertLess(shower_head_motion(7.75)[0], -29)
        self.assertNotEqual(0, shower_head_motion(7.2)[1])
        self.assertGreater(abs(shower_head_motion(7.25)[1]), 10)
        self.assertEqual((0.0, 0.0), shower_head_motion(10))
        self.assertAlmostEqual(shower_head_motion(7.2)[1], shower_head_motion(24.2)[1])

    def test_coffee_has_a_sigh_and_a_sustained_wakeful_spell(self):
        from gdo.video.Duck3DWorker import coffee_pose
        self.assertEqual((.3, 0.0), coffee_pose(1))
        self.assertGreater(coffee_pose(6.25)[1], .9)
        self.assertEqual(1.0, coffee_pose(13)[0])
        self.assertEqual(1.0, coffee_pose(20)[0])
        self.assertEqual(.3, coffee_pose(23)[0])

    def test_coffee_sip_is_followed_by_two_smacks(self):
        from gdo.video.Duck3DWorker import coffee_sip
        self.assertEqual((0.0, 0), coffee_sip(3))
        self.assertEqual((1.0, 0), coffee_sip(9.5))
        self.assertEqual((0.0, 4), coffee_sip(11.2))
        self.assertEqual((0.0, 0), coffee_sip(11.3))
        self.assertEqual((0.0, 4), coffee_sip(11.45))

    def test_sleep_smacks_are_occasional(self):
        from gdo.video.Duck3DWorker import sleep_mouth_frame
        self.assertEqual(0, sleep_mouth_frame(1))
        self.assertEqual(4, sleep_mouth_frame(7.05))
        self.assertEqual(0, sleep_mouth_frame(7.2))
        self.assertEqual(4, sleep_mouth_frame(7.35))
        self.assertEqual(0, sleep_mouth_frame(8))

    def test_fringe_snaps_away_then_returns_slowly(self):
        from gdo.video.Duck3DWorker import goth_hair_motion
        self.assertEqual((0.0, 0.0), goth_hair_motion(2.0))
        self.assertGreater(goth_hair_motion(4.18)[1], .9)
        self.assertEqual(1.0, goth_hair_motion(4.5)[0])
        self.assertGreater(goth_hair_motion(6.0)[0], goth_hair_motion(7.0)[0])
        self.assertEqual((0.0, 0.0), goth_hair_motion(8.5))


@unittest.skipUnless(importlib.util.find_spec('panda3d') and importlib.util.find_spec('gltf')
                     and os.environ.get('DISPLAY'), 'optional 3D dependencies and X11 required')
class Duck3DWorkerTest(unittest.TestCase):
    def test_source_control_and_shutdown(self):
        from gdo.video.Duck3DSource import Duck3DSource
        source = Duck3DSource()
        try:
            deadline = time.monotonic() + 10
            while source.snapshot() is None and time.monotonic() < deadline:
                time.sleep(.05)
            self.assertIsNotNone(source.snapshot())
            frame_number, frame = source.next_frame(0)
            self.assertEqual('RGBA', frame.mode)
            after, fresh = source.next_frame(frame_number, timeout=1)
            self.assertGreater(after, frame_number)
            self.assertIsNot(fresh, frame)
            source.update(mode='quacking', speaking=True)
            source.update(mode='lol')
            source.update(mode='hello')
            # Exercise the mode without opening the real PulseAudio session.
            with patch('gdo.audio.module_audio.module_audio.instance'), patch('gdo.video.MusicBeat.MusicBeat'), \
                    patch('gdo.video.MixxxMusic.MixxxMusic'):
                source.update(mode='music')
            source.update(mode='drunk')
            source.update(mode='teacher')
            source.update(mode='xd')
            source.update(mode='sorry')
            source.update(mode='trip')
            source.update(mode='nerd')
            source.update(mode='tired')
            source.update(mode='zzz')
            source.update(mode='coffee')
            source.update(mode='shower')
            source.update(mode='cast')
            source.update(mode='zombie')
            source.update(mode='pirate')
            source.update(mode='ghost')
            source.update(mode='work')
            source.update(mode='bday')
            source.update(mode='cheers')
            source.update(mode='goth')
            with self.assertRaises(ValueError):
                source.update(mode='invalid')
        finally:
            source.close()
        self.assertIsNotNone(source.process.poll())

    def test_ghost_is_translucent_and_idle_restores_opacity(self):
        from gdo.video.Duck3DSource import Duck3DSource
        source = Duck3DSource()
        try:
            source.wait_ready(timeout=10)
            source.update(mode='ghost')
            time.sleep(1)
            ghost = source.snapshot().getchannel('A')
            source.update(mode='idle')
            time.sleep(1)
            idle = source.snapshot().getchannel('A')
            self.assertLess(sum(ghost.histogram()[220:]), sum(idle.histogram()[220:]) * .6)
            self.assertGreater(sum(ghost.histogram()[10:]), 1000)
        finally:
            source.close()

    def test_model_has_independent_wing_joints(self):
        import gltf
        from panda3d.core import NodePath
        from direct.actor.Actor import Actor

        model = Path(__file__).resolve().parents[1] / 'assets/duck/mira-duck.glb'
        root = NodePath(gltf.load_model(str(model)))
        actor = Actor(root.find('**/Wing rig'), copy=False)
        self.assertTrue({'WingBase', 'WingTip'} <= {joint.getName() for joint in actor.getJoints()})

    def test_both_output_adapters_receive_live_frames_and_stop(self):
        from gdo.video.DesktopOverlay import DesktopOverlay
        from gdo.video.DuckFrame import decode_frame
        from gdo.video.VideoConnector import VideoConnector

        compositor = VideoConnector()
        compositor.worker = MagicMock()
        compositor.worker.is_alive.return_value = True
        compositor.duck3d(True)
        live = compositor.effects.get('duck')
        try:
            compositor.duck_animation('quacking')
            compositor.duck_animation('lol')
            compositor.speech_start('id', 'Hello')
            deadline = time.monotonic() + 10
            while live.source.snapshot() is None and time.monotonic() < deadline:
                time.sleep(.05)
            self.assertIsNotNone(live.source.snapshot())
            compositor.speech_end('id')
        finally:
            compositor.duck3d(False)
        self.assertIsNotNone(live.source.process.poll())

        overlay = DesktopOverlay(screensharing=True)
        overlay.process = MagicMock()
        overlay.process.poll.return_value = None
        with patch.object(overlay, '_send_payload') as send:
            overlay.duck3d(True)
            source = overlay.duck_source
            try:
                overlay.duck_animation('quacking')
                overlay.duck_animation('lol')
                deadline = time.monotonic() + 10
                while not any(call.args[0].get('effect') == 'duck_frame' for call in send.call_args_list) and time.monotonic() < deadline:
                    time.sleep(.05)
                frame = next(call.args[0]['rgba'] for call in send.call_args_list if call.args[0].get('effect') == 'duck_frame')
                alpha = decode_frame(frame)[3::4]
                self.assertEqual((0, 255), (min(alpha), max(alpha)))
            finally:
                overlay.duck(False)
            self.assertIsNotNone(source.process.poll())

    def test_transparent_frame_and_mode_switch(self):
        worker = Path(__file__).resolve().parents[1] / 'Duck3DWorker.py'
        process = subprocess.Popen([sys.executable, str(worker)], stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
        frame_size = 256 * 256 * 4

        def frame():
            data = bytearray()
            while len(data) < frame_size:
                self.assertTrue(select.select([process.stdout], [], [], 10)[0], 'renderer timed out')
                chunk = os.read(process.stdout.fileno(), frame_size - len(data))
                self.assertTrue(chunk, 'renderer exited before a complete frame')
                data.extend(chunk)
            return bytes(data)

        try:
            first = frame()
            self.assertEqual(0, min(first[3::4]))
            self.assertEqual(255, max(first[3::4]))
            self.assertGreater(sum(alpha > 0 for alpha in first[3::4]), 5000, 'whole duck, not only beak')
            process.stdin.write((json.dumps({'mode': 'quacking', 'speaking': True}) + '\n').encode())
            changed = frame()
            self.assertNotEqual(first, changed)
            process.stdin.write(b'{"mode":"pirate"}\n')
            pirate_frames = [frame() for _ in range(12)]
            self.assertTrue(any(candidate != first for candidate in pirate_frames))
            process.stdin.write(b'{"mode":"bday"}\n')
            birthday_frames = [frame() for _ in range(20)]
            self.assertTrue(any(candidate != first for candidate in birthday_frames))
            self.assertGreater(len(set(birthday_frames)), 1)
            process.stdin.write(b'{"stop":true}\n')
            # Closing the reader also releases a producer blocked in write.
            process.stdout.close()
            self.assertEqual(0, process.wait(timeout=10))
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)
            process.stdin.close()
            process.stderr.close()
