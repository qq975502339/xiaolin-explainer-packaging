import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'xiaolin-explainer-packaging'
SCRIPTS = SKILL / 'scripts'
ENGINE = SKILL / 'templates' / 'engine'
sys.path.insert(0, str(SCRIPTS))

import check_nohost


class NohostGuardrailsTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.proj = Path(self._tmp.name) / 'proj'
        (self.proj / 'src' / 'data').mkdir(parents=True)
        (self.proj / 'public' / 'props' / 't').mkdir(parents=True)
        for name in ('a.png', 'b.png', 'c.png', 'd.png'):
            Image.new('RGBA', (64, 64), (200, 120, 80, 255)).save(self.proj / 'public' / 'props' / 't' / name)

    def _write_shots(self, data):
        p = self.proj / 'src' / 'data' / 'shots.json'
        p.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        return p

    def test_repo_clean_single_engine(self):
        self.assertFalse((SKILL / 'nohost').exists())
        self.assertTrue((SKILL / 'references' / 'nohost.md').is_file())
        self.assertTrue((SCRIPTS / 'check_nohost.py').is_file())
        self.assertTrue((SCRIPTS / 'motion_check.py').is_file())
        skill_text = (SKILL / 'SKILL.md').read_text(encoding='utf-8')
        self.assertIn('路径 A', skill_text)
        self.assertIn('路径 B', skill_text)
        self.assertIn('references/nohost.md', skill_text)

    def test_check_nohost_catches_all_defect_classes(self):
        bad_shots = {
            'total': 30.0,
            'theme': {'name': 'ghibli'},
            'blocks': [
                {'t0': 0.0, 't1': 10.0, 'scene': 's1', 'aroll': 'hide'},
                {'t0': 10.0, 't1': 20.0, 'scene': 's2', 'aroll': 'hide'},
                {'t0': 20.0, 't1': 25.0, 'scene': 's3', 'aroll': 'hide'},
                {'t0': 25.0, 't1': 30.0, 'scene': 's4', 'aroll': 'hide'},
            ],
            'scenes': {
                's1': {
                    't0': 0.0, 'bg': {'type': 'dark'},
                    'cam': [{'t': 0, 'x': 960}, {'t': 2, 'x': 900}, {'t': 4, 'x': 1020}, {'t': 6, 'x': 920}],
                    'els': [
                        {'k': 'formula6', 't': 0.1, 'toks': [{'s': 'X', 't': 3.5}]},
                        {'k': 'prop', 't': 0.5, 'src': 'props/t/a.png', 'copies': 6, 'loop': True},
                        {'k': 'tag', 't': 9.4, 'x': 960, 'y': 920, 'txt': 'bad'},
                    ],
                },
                's2': {
                    't0': 10.0, 'bg': {'type': 'dark'},
                    'els': [
                        {'k': 'pie6', 't': 10.1, 'slices': [{'l': '主', 'v': 50, 't': 18.0}, {'l': '次', 'v': 50, 't': 10.5}]},
                        {'k': 'prop', 't': 10.2, 'src': 'props/t/a.png', 'copies': 5, 'loop': True},
                    ],
                },
                's3': {
                    't0': 20.0, 'bg': {'type': 'dark'},
                    'els': [
                        {'k': 'prop', 't': 20.2, 'src': 'props/t/a.png', 'copies': 4, 'loop': True},
                        {'k': 'prop', 't': 20.3, 'src': 'props/t/missing.png'},
                    ],
                },
                's4': {
                    't0': 25.0, 'bg': {'type': 'dark'},
                    'els': [
                        {'k': 'prop', 't': 25.2, 'src': 'props/t/a.png'},
                    ],
                },
            },
        }
        sp = self._write_shots(bad_shots)
        rep = check_nohost.check_project(sp, project_dir=self.proj)
        self.assertFalse(rep['ok'])
        codes = {e['code'] for e in rep['errors']}
        for expected in ('opening_wait', 'trailing_dwell', 'slice_order', 'prop_reuse',
                         'loop_prop_abuse', 'missing_asset', 'subtitle_overlap',
                         'scene_sway', 'camera_oscillation'):
            self.assertIn(expected, codes)

    def test_check_nohost_passes_clean_and_exports_triplets(self):
        good_shots = {
            'total': 12.8,
            'theme': {'name': 'ghibli'},
            'blocks': [
                {'t0': 0.0, 't1': 2.8, 'scene': 'title', 'aroll': 'hide'},
                {'t0': 2.8, 't1': 12.8, 'scene': 'main', 'aroll': 'hide'},
            ],
            'scenes': {
                'title': {
                    't0': 0.0, 'bg': {'type': 'title'},
                    'els': [{'k': 'titlecard', 't': 0.05, 'l2': '标题'}],
                },
                'main': {
                    't0': 2.8, 'bg': {'type': 'paper'}, 'sway': 0,
                    'els': [
                        {'k': 'line6', 't': 2.85, 'src': '来源：IMF 2025', 'reveal': [[3.2, 4]]},
                        {'k': 'prop', 't': 3.2, 'src': 'props/t/b.png', 'copies': 4, 'loop': True},
                        {'k': 'tag', 't': 9.8, 'x': 960, 'y': 780, 'txt': '清晰停留'},
                    ],
                },
            },
        }
        sp = self._write_shots(good_shots)
        triplets = self.proj / 'keyframes_3x.json'
        rc = check_nohost.main([str(sp), '--project-dir', str(self.proj), '--triplets', str(triplets), '--json'])
        self.assertEqual(rc, 0)
        kfs = json.loads(triplets.read_text(encoding='utf-8'))
        # 1 frame for title card + 3 frames (open/mid/end) for content scene
        self.assertEqual(len(kfs), 4)
        self.assertEqual([k[0] for k in kfs], ['00_title', '01_main_open', '01_main_mid', '01_main_end'])

    def test_sheet_and_audit_fail_on_missing_frames(self):
        stills = self.proj / 'stills'
        stills.mkdir()
        Image.new('RGB', (160, 90), (20, 40, 60)).save(stills / 'f_00000.png')
        kfp = self.proj / 'kf.json'
        kfp.write_text(json.dumps([['第一帧', 0], ['第二帧', 24]], ensure_ascii=False), encoding='utf-8')
        # Partial missing frame must fail
        r_miss = subprocess.run([sys.executable, str(SCRIPTS / 'sheet.py'), str(stills), str(kfp), '6'],
                                capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertNotEqual(r_miss.returncode, 0)
        self.assertIn('missing keyframe', r_miss.stderr.lower())

        # Adding second frame must pass
        Image.new('RGB', (160, 90), (60, 40, 20)).save(stills / 'f_00024.png')
        r_ok = subprocess.run([sys.executable, str(SCRIPTS / 'sheet.py'), str(stills), str(kfp), '6'],
                              capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertEqual(r_ok.returncode, 0, r_ok.stderr)
        self.assertTrue((stills / 'sheet_0.jpg').is_file())

        # Audit with SKIP=1 and missing frames must fail non-zero
        self._write_shots({'total': 2.0})
        env = dict(os.environ, SKIP='1')
        r_aud = subprocess.run([sys.executable, str(SCRIPTS / 'audit.py'), 'video.mp4', '24'],
                               cwd=self.proj, env=env, capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertNotEqual(r_aud.returncode, 0)

    def test_mix_audio_missing_bgm_fails_fast_and_short_segment_safe(self):
        shutil.copy(ENGINE / 'story_core.py', self.proj / 'story_core.py')
        (self.proj / 'sfx.json').write_text('[]', encoding='utf-8')
        (self.proj / 'timeline.json').write_text(json.dumps([
            {'id': 'C1', 'kind': 'card', 'dur': 0.5},
        ]), encoding='utf-8')
        (self.proj / 'project.json').write_text(json.dumps({
            'music': [{'src': 'music/does_not_exist.mp3', 't0': 'C1', 't1': 'C1.end'}]
        }), encoding='utf-8')
        r_bad = subprocess.run([sys.executable, str(SCRIPTS / 'mix_audio.py'), 'timeline.json', 'out.wav'],
                               cwd=self.proj, capture_output=True, text=True, timeout=15)
        self.assertNotEqual(r_bad.returncode, 0)

        # Short 0.1s music segment with default 0.6s/0.8s fades must not crash
        (self.proj / 'public' / 'music').mkdir(parents=True, exist_ok=True)
        bgm = self.proj / 'public' / 'music' / 'tone.wav'
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=1',
                        '-ar', '48000', '-ac', '2', str(bgm)], check=True)
        (self.proj / 'project.json').write_text(json.dumps({
            'music': [{'src': 'music/tone.wav', 't0': 0.0, 't1': 0.1, 'fi': 0.6, 'fo': 0.8}]
        }), encoding='utf-8')
        r_short = subprocess.run([sys.executable, str(SCRIPTS / 'mix_audio.py'), 'timeline.json', 'out.wav'],
                                 cwd=self.proj, capture_output=True, text=True, timeout=15)
        self.assertEqual(r_short.returncode, 0, r_short.stderr)
        self.assertTrue((self.proj / 'out.wav').is_file())


if __name__ == '__main__':
    unittest.main()
