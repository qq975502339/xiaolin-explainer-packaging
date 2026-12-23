import array
import base64
from io import BytesIO
import json
import math
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


SKILL = Path(__file__).resolve().parents[1] / 'xiaolin-explainer-packaging'
SCRIPTS = SKILL / 'scripts'
ENGINE = SKILL / 'templates' / 'engine'
sys.path.insert(0, str(SCRIPTS))

import gen_host
import vidu_avatar


class MediaPipelineTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.project = self.work / 'project'
        self.project.mkdir()
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.work)
        env = {key: value for key, value in os.environ.items()
               if not key.startswith(('VIDU_', 'VOLC_', 'ARK_TTS_'))}
        env_patch = patch.dict(os.environ, env, clear=True)
        env_patch.start()
        self.addCleanup(env_patch.stop)
        self.config = self.project / '.env'
        self.config.write_text('VOLC_SPEECH_API_KEY=project-voice\nVIDU_API_KEY=project-avatar\n', encoding='utf-8')
        (self.work / '.env').write_text('VOLC_SPEECH_API_KEY=wrong-voice\nVIDU_API_KEY=wrong-avatar\n', encoding='utf-8')

    def cli(self, script, *args):
        file = SCRIPTS / f'{script}.py'
        with patch.object(sys, 'argv', [str(file), *map(str, args)]):
            runpy.run_path(str(file), run_name='__main__')

    def test_watercolor_icons(self):
        icons = ENGINE / 'public/icons'
        names = json.loads((ENGINE / 'src/ghibli-icons.json').read_text('utf-8-sig'))
        self.assertEqual(sorted(names), sorted(f.stem for f in icons.glob('*.png')))
        for name in names:
            png = (icons / 'ghibli' / (name + '.png')).read_bytes()
            self.assertEqual(png[:4], bytes([137, 80, 78, 71]))
            self.assertEqual(png[25], 6)  # RGBA
            self.assertNotEqual(png, (icons / (name + '.png')).read_bytes())

    def test_analysis_errors(self):
        for command in ('sheet', 'scenes'):
            with patch('subprocess.run', return_value=subprocess.CompletedProcess([], 1, '', 'bad source')):
                with self.assertRaisesRegex(SystemExit, 'bad source'):
                    self.cli('footage', command, 'absent.mp4', '--to', 4)
        with patch('subprocess.run', return_value=subprocess.CompletedProcess([], 0, '', '')):
            with self.assertRaisesRegex(SystemExit, '未读到视频帧'):
                self.cli('footage', 'scenes', 'absent.mp4', '--to', 4)
            with self.assertRaisesRegex(SystemExit, '未生成联系表'):
                self.cli('footage', 'sheet', 'absent.mp4', '--to', 4)

    def test_footage_propagates_failure_and_requires_reported_output(self):
        with patch.dict(os.environ, {'YTDLP_BIN': sys.executable}):
            for args in [('search', 'test'), ('get', 'test')]:
                with patch('subprocess.run', return_value=subprocess.CompletedProcess([], 9, '')):
                    with self.assertRaises(SystemExit) as exc:
                        self.cli('footage', *args)
                    self.assertEqual(exc.exception.code, 9)
            footage = self.work / 'footage'
            footage.mkdir(exist_ok=True)
            (footage / 'test.mp4.part').write_bytes(b'partial')
            with patch('subprocess.run', return_value=subprocess.CompletedProcess([], 0, '')):
                with self.assertRaisesRegex(SystemExit, '未生成可用文件'):
                    self.cli('footage', 'get', 'test')
            extracted = footage / '声音.m4a'
            extracted.write_bytes(b'downloaded media')
            with patch('subprocess.run', return_value=subprocess.CompletedProcess([], 0, f'{extracted}\n')) as run:
                self.cli('footage', 'get', 'test', '--audio')
                self.assertIn('after_move:filepath', run.call_args.args[0])

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg is required')
    def test_voice_avatar_bite_story_and_mix(self):
        media = self.project / 'source.mp4'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=360x200:rate=24',
                        '-f', 'lavfi', '-i', 'sine=frequency=430', '-t', '4', '-c:v', 'libx264', '-c:a', 'aac', str(media)], check=True)
        script = self.project / 'script.json'
        portrait = self.project / 'portrait.png'
        portrait.write_bytes(b'portrait fixture for simulated upload')
        pcm = array.array('h', (int(3700 * math.sin(i * math.tau * 430 / 24000)) for i in range(24000)))
        spoken = '测试词语'
        events = [
            {'event':'audio', 'audio':base64.b64encode(pcm.tobytes()).decode()},
            {'event':'alignment', 'words':[{'word':ch, 'startTime':a, 'endTime':b}
                for ch,a,b in zip(spoken,[.03,.25,.50,.75],[.24,.49,.74,.98])]},
            {'event':'final', 'reason':'TTS_STREAM_FINAL_REASON_CLOSED', 'is_final':True},
        ]

        def write_script(pin):
            script.write_text(json.dumps({'lines': [{'id':'s01', 'text':spoken,
                'bite':{'parts':[['source.mp4',pin,1.0,'原声字幕',-3]]}}]}), encoding='utf-8')

        def tts_response(request, **kwargs):
            self.assertEqual(request.get_header('X-api-key'), 'project-voice')
            return BytesIO('\n'.join(map(json.dumps, events)).encode())

        write_script(0.0)
        with patch('urllib.request.urlopen', side_effect=tts_response) as tts:
            self.cli('temp_voice', script)
            self.cli('make_bites', self.project)
            bite = self.project / 'public/clips/bite_s01.mp4'
            original = bite.read_bytes()
            write_script(2.0)
            self.cli('temp_voice', script)
            for command in [('build_timeline', self.project),
                            ('gen_host', self.project, '--image', portrait, '--offline')]:
                with self.assertRaisesRegex(SystemExit, 'make_bites'):
                    self.cli(*command)
            self.assertFalse((self.project / 'timeline.json').exists())
            self.cli('make_bites', self.project)
        self.assertEqual(tts.call_count, 1)
        self.assertNotEqual(bite.read_bytes(), original)
        stamp = bite.stat().st_mtime_ns
        self.cli('make_bites', self.project)
        self.assertEqual(bite.stat().st_mtime_ns, stamp)

        # Exercise request serialization, polling and download without submitting a real task.
        os.environ.pop('VIDU_API_KEY')
        raw = media.read_bytes()

        def avatar_response(request, timeout):
            if request.full_url == 'https://fake-media.invalid/result.mp4':
                return BytesIO(raw)
            self.assertEqual(request.get_header('Authorization'), 'Token project-avatar')
            if request.data:
                body = json.loads(request.data)
                self.assertEqual(body['model'], 'vidu-s3')
                self.assertTrue(json.loads(body['timeline'])['actions'])
                return BytesIO(b'{"state":"created","task_id":"fixture"}')
            return BytesIO(b'{"state":"success","creations":[{"url":"https://fake-media.invalid/result.mp4"}]}')

        with patch.object(vidu_avatar, 'open_url', side_effect=avatar_response) as avatar:
            self.cli('gen_host', self.project, '--image', portrait, '--dry-run')
            self.assertEqual(avatar.call_count, 0)
            self.cli('gen_host', self.project, '--image', portrait)
            self.cli('gen_host', self.project, '--image', portrait, '--offline')
        self.assertEqual(avatar.call_count, 3)
        clips = json.loads((self.project / 'timeline.json').read_text('utf-8'))
        self.assertEqual([clip['id'] for clip in clips], ['s01','bite_s01'])
        self.assertGreater(clips[0]['chars'][2][1], .4)
        self.assertEqual(clips[1]['gain'], .7079)
        gen_host.validate_video(self.project / 'public/clips/s01.mp4', clips[0]['dur'])

        cut = self.project / 'public/cut/test'
        cut.mkdir(parents=True)
        (cut / 'box.json').write_text('{"w":200,"h":100,"frames":1}', encoding='utf-8')
        (self.project / 'scenes.py').write_text(
            'g=G("s01")\ns=Scene("cut",0)\nadd_cut(s,0,"test",w=400)\n'
            'show(s,0,g.t1)\nKF.append(("keyword",g.k("词语")))\n', encoding='utf-8')
        python = [sys.executable, '-X', 'utf8', '-B']
        shutil.copyfile(ENGINE / 'story_core.py', self.project / 'story_core.py')
        subprocess.run([*python, 'story_core.py', 'timeline.json', 'scenes.py'], cwd=self.project, check=True)
        shots = json.loads((self.project / 'src/data/shots.json').read_text('utf-8'))
        element = shots['scenes']['cut']['els'][0]
        self.assertEqual((element['w'],element['h'],element['s']), (200,100,2))
        frame = json.loads((self.project / 'keyframes.json').read_text('utf-8'))[0][1]
        self.assertEqual(frame, round(clips[0]['chars'][2][1]*24))
        subprocess.run([*python,str(SCRIPTS/'mix_audio.py'),'timeline.json','mix.wav'], cwd=self.project, check=True)
        self.assertGreater((self.project / 'mix.wav').stat().st_size, 1000)


if __name__ == '__main__':
    unittest.main()
