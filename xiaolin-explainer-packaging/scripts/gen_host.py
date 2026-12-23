# -*- coding: utf-8 -*-
"""数字人口播闭环：一张人物图片 + 逐句配音 → 每句一段 1920×1080 / 24fps 带配音的 public/clips/<id>.mp4。

默认使用 Vidu S3 云端离线 API（VIDU_API_KEY 写在工程根目录或 skill 根目录的 .env）。

流程：
  1. 写 script.json（lines: [{id, text, say?, gap?}]），用 temp_voice.py 出逐句配音：
       python3 scripts/temp_voice.py <工程>/script.json
       → voice/<id>.wav、voice/timeline.json（豆包字时刻）
  2. 生成数字人并写好口播片段（每句只提交这一句的配音，不生成整条长视频）：
       python3 scripts/gen_host.py <工程> --image <正脸照.png> [--dry-run]
       → host_gen/vidu-s3/<id>/clip.mp4（缓存，不重复计费）
       → public/clips/<id>.mp4（1920×1080、24fps、含这句配音）
       → timeline.json（xiaolin 分镜时间线，之后可直接 story_core.py）
  3. 写分镜 scenes.py → story_core.py → render_chunks.sh → mix_audio.py → finalize.sh

其它参数：
  --resolution 720p|1080p|2K   默认读 VIDU_RESOLUTION 或 720p
  --prompt "..."               本片动作描述（不写按台词自动编排表演时间轴）
  --auto-motion                关闭表演编排，由 Vidu 平台自动生成动作
  --redo                       强制重做全部句子（可能再次扣费；失败重试请直接重跑原命令）
  --offline                    不调接口，只复用 host_gen/vidu-s3 已有视频并重新封装
  --only s01,s03               只处理指定句子
  --no-timeline                生成 clip 后不自动写工程根目录的 timeline.json
  --tail 0.4                   最后一句说完后多留的秒数（写进 timeline.json）
  --dry-run                    只打印每句时长和表演动作，不上传、不调用接口、不写文件
"""
import argparse
import base64
import hashlib
import io
import json
import math
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from fractions import Fraction
from pathlib import Path

import build_timeline
import host_motion
import vidu_avatar as vidu
from env_util import load_env

IMAGE_MIMES = ('image/jpeg', 'image/png', 'image/webp')
AUDIO_MIMES = ('audio/mpeg', 'audio/wav', 'audio/flac')
VIDEO_EXT = re.compile(r'\.(mp4|mov|webm|m4v)(\?|#|$)', re.I)


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def ff_dur(path):
    return float(subprocess.check_output(
        ['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(path)]))


def validate_video(path, duration):
    """容器可能有更长的音轨。按视频流时长和实际可解码帧数做双重检查。"""
    try:
        probe = subprocess.check_output([
            'ffprobe', '-v', 'error', '-select_streams', 'v:0', '-count_frames',
            '-show_entries', 'stream=duration,avg_frame_rate,nb_read_frames', '-of', 'json', str(path)])
        stream = json.loads(probe)['streams'][0]
        fps = float(Fraction(stream['avg_frame_rate']))
        frames = int(stream['nb_read_frames'])
        seconds = float(stream['duration'])
        if fps <= 0 or frames <= 0 or not math.isfinite(seconds) or seconds <= 0:
            raise ValueError
    except (subprocess.CalledProcessError, KeyError, IndexError, ValueError, ZeroDivisionError):
        raise RuntimeError(f'{Path(path).name} 缺少可用视频轨道或无法读取帧数') from None
    if min(seconds, frames / fps) + min(.15, 1 / fps) + 1e-6 < duration:
        raise RuntimeError(f'视频轨道不足：实际 {seconds:.3f}s、{frames} 帧，预期 {duration:.3f}s')


def data_uri(path, kind):
    """把本地图/音频转成 Vidu 接受的 data:<mime>;base64,..."""
    path = Path(path)
    ctype = {'.wav': 'audio/wav', '.mp3': 'audio/mpeg'}.get(path.suffix.lower())
    ctype = ctype or (mimetypes.guess_type(path.name)[0] or '').lower()
    allowed = IMAGE_MIMES if kind == 'image' else AUDIO_MIMES
    data = path.read_bytes()
    if ctype not in allowed:
        if kind == 'image':
            try:
                from PIL import Image
            except ImportError:
                raise SystemExit('图片不是 JPG/PNG/WebP，转 PNG 需要 Pillow：pip install Pillow')
            buf = io.BytesIO()
            Image.open(path).save(buf, format='PNG')
            data, ctype = buf.getvalue(), 'image/png'
        else:
            raise SystemExit(f'音频格式 {ctype or path.suffix} 不被支持：Vidu 收 MP3 / WAV')
    if len(data) > 40 * 1024 * 1024:
        raise SystemExit(f'{path.name} 有 {len(data) / 1048576:.1f}MB，太大了：请压缩素材')
    return f'data:{ctype};base64,' + base64.b64encode(data).decode('ascii')


def download(url, dst):
    req = urllib.request.Request(url, headers={'User-Agent': 'xiaolin-explainer-packaging'})
    with vidu.open_url(req, 600) as r, open(dst, 'wb') as f:
        shutil.copyfileobj(r, f)


def prepare_audio(src_wav, dst_wav, target_dur):
    """把这一句的 TTS wav 补齐到这一句在时间线里的总时长（含句后停顿），让数字人自然闭嘴等待。"""
    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(src_wav),
                    '-af', 'apad', '-t', f'{target_dur:.4f}', '-ar', '48000', '-ac', '1', str(dst_wav)], check=True)


def mux_clip(raw_clip, wav, out_path, target_dur, fps=24, width=1920, height=1080):
    """把生成的数字人视频转成 xiaolin 能直接用的 mp4：1920×1080、24fps、带这句配音。"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(out_path.stem + '.tmp.mp4')
    vf = (f'[0:v]fps={fps},scale={width}:{height}:force_original_aspect_ratio=increase,'
          f'crop={width}:{height},setsar=1,tpad=stop_mode=clone:stop_duration=2,setpts=PTS-STARTPTS[v]')
    af = '[1:a]aresample=48000,aformat=channel_layouts=stereo,apad,asetpts=PTS-STARTPTS[a]'
    subprocess.run([
        'ffmpeg', '-v', 'error', '-y', '-i', str(raw_clip), '-i', str(wav),
        '-filter_complex', vf + ';' + af, '-map', '[v]', '-map', '[a]',
        '-t', f'{target_dur:.4f}', '-r', str(fps), '-c:v', 'libx264', '-preset', 'medium', '-crf', '18',
        '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', str(tmp),
    ], check=True)
    tmp.replace(out_path)


def plan_action(p, index, prompt, auto_motion):
    if auto_motion:
        return []
    beat = {'start': 0.0, 'end': p['speech'], 'text': p['text'], 'chars': p['chars']}
    shot = {'id': p['id'], 't0': 0.0, 't1': p['clip_dur'], 'dur': p['clip_dur'],
            'host': 'full', 'says': p['text'], 'prompt': prompt}
    return host_motion.plan(shot, [beat], index, prompt)


def process_line(p, index, *, project, image, image_sha, image_data, resolution, prompt, auto_motion, args):
    sid = p['id']
    out_dir = project / 'host_gen' / vidu.MODEL / sid
    out_dir.mkdir(parents=True, exist_ok=True)
    clip = out_dir / 'clip.mp4'
    audio = out_dir / 'audio.wav'
    pending = out_dir / 'task.json'
    done = out_dir / 'meta.json'
    src_wav = project / 'voice' / f'{sid}.wav'
    if not src_wav.exists():
        raise SystemExit(f'{sid}：缺少配音 {src_wav}（先跑 temp_voice.py）')
    prepare_audio(src_wav, audio, p['clip_dur'])
    actions = plan_action(p, index, prompt, auto_motion)
    meta = {
        'provider': vidu.MODEL, 'image_sha': image_sha, 'audio_sha': sha256(audio),
        'duration': p['clip_dur'], 'speech_duration': p['speech'], 'orientation': 'horizontal',
        'resolution': resolution, 'endpoint': vidu.base_url(), 'actions': actions,
        'prompt': prompt,
    }
    if args.offline:
        if pending.exists():
            raise SystemExit(f'{sid}：有未完成的 Vidu 任务，不能离线复用旧视频')
        if not clip.is_file() or not done.is_file():
            raise SystemExit(f'{sid}：--offline 需要已有的 {clip} 和生成记录')
        if json.loads(done.read_text('utf-8')).get('request') != meta:
            raise SystemExit(f'{sid}：已有视频和当前形象图、配音或生成参数不匹配，不能离线复用（去掉 --offline 重新生成）')
        validate_video(clip, p['clip_dur'])
        print(f'{sid}：复用离线视频 {clip}')
        return clip
    if not args.redo:
        if clip.is_file() and done.is_file() and not pending.exists():
            try:
                same = json.loads(done.read_text('utf-8')).get('request') == meta
            except Exception:
                same = False
            if same:
                try:
                    validate_video(clip, p['clip_dur'])
                except RuntimeError:
                    same = False
            if same:
                print(f'{sid}：参数没变，复用 Vidu 视频')
                return clip
    task_id = None
    if pending.exists() and not args.redo:
        try:
            prev = json.loads(pending.read_text('utf-8'))
        except Exception:
            prev = {}
        if prev.get('request') == meta and prev.get('task_id'):
            task_id = prev['task_id']
            print(f'  {sid}：续查 Vidu 任务 {task_id}')
    if not task_id:
        upload_audio = audio
        if audio.stat().st_size > 4 * 1024 * 1024:
            compact = out_dir / 'audio.mp3'
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(audio), '-b:a', '96k', str(compact)], check=True)
            upload_audio = compact
        if p['clip_dur'] < 1 and actions:
            padded = out_dir / 'padded.wav'
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(audio), '-af', 'apad', '-t', '1', str(padded)], check=True)
            upload_audio = padded
        print(f'  {sid}：提交 Vidu（{p["speech"]:.2f}s 配音 / 片段 {p["clip_dur"]:.2f}s）…')
        task_id = vidu.submit(image_data, data_uri(upload_audio, 'audio'), resolution, actions)
        print(f'  Vidu task_id={task_id}')
        draft = out_dir / 'task.tmp'
        draft.write_text(json.dumps({'task_id': task_id, 'request': meta}, ensure_ascii=False), 'utf-8')
        draft.replace(pending)
    try:
        url = vidu.poll(task_id, args.timeout, args.poll)
    except vidu.TaskFailed:
        pending.unlink(missing_ok=True)
        raise
    except (RuntimeError, OSError, ValueError, subprocess.CalledProcessError) as e:
        raise SystemExit(f'{sid}：Vidu 生成失败：{vidu.safe_message(e)}') from None
    tmp = out_dir / 'clip.part.mp4'
    try:
        download(url, tmp)
    except Exception as e:
        raise SystemExit(f'{sid}：下载 Vidu 视频失败：{e}') from None
    try:
        validate_video(tmp, p['clip_dur'])
    except RuntimeError as e:
        tmp.unlink(missing_ok=True)
        pending.unlink(missing_ok=True)
        raise SystemExit(f'{sid}：{e}') from None
    tmp.replace(clip)
    done.write_text(json.dumps({'request': meta, 'task_id': task_id}, ensure_ascii=False, indent=1), 'utf-8')
    pending.unlink(missing_ok=True)
    return clip


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('project', type=Path)
    ap.add_argument('--image', type=Path, required=True, help='正脸 / 半身照（JPG/PNG/WebP）')
    ap.add_argument('--resolution', default=None, help='Vidu 分辨率：720p / 1080p / 2K')
    ap.add_argument('--prompt', default=None, help='动作描述；不写按台词自动编排')
    ap.add_argument('--auto-motion', action='store_true', help='关闭表演编排，由 Vidu 自动生成动作')
    ap.add_argument('--redo', action='store_true', help='强制重做全部句子（可能再次扣费）')
    ap.add_argument('--offline', action='store_true', help='只复用已有 host_gen 视频，不调接口')
    ap.add_argument('--only', default=None, help='只处理这些句子，逗号分隔，如 s01,s03')
    ap.add_argument('--no-timeline', action='store_true', help='不自动写工程根目录 timeline.json')
    ap.add_argument('--tail', type=float, default=0.4, help='最后一句后的留白秒数（默认 0.4）')
    ap.add_argument('--poll', type=float, default=5.0)
    ap.add_argument('--timeout', type=float, default=1800.0)
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()

    if args.offline and args.redo:
        ap.error('--offline 和 --redo 不能同时用')
    project = args.project.resolve()
    load_env(project_dir=project)
    image = args.image.resolve()
    if not image.exists():
        raise SystemExit(f'找不到人物图片：{image}')
    resolution = args.resolution or os.environ.get('VIDU_RESOLUTION') or '720p'
    if resolution not in vidu.RESOLUTIONS:
        ap.error(f'Vidu 分辨率可选 {"/".join(vidu.RESOLUTIONS)}')
    prompt = args.prompt
    if not args.no_timeline and not args.dry_run:
        build_timeline.check_bites(project, args.tail)
    plan = build_timeline.plan_lines(project, args.tail)
    only = {x.strip() for x in args.only.split(',') if x.strip()} if args.only else None
    if only:
        unknown = only - {p['id'] for p in plan}
        if unknown:
            ap.error(f'--only 里有不存在的句子：{", ".join(sorted(unknown))}')
    print(f'工程：{project}  人物图：{image.name}  分辨率：{resolution}  共 {len(plan)} 句')
    if not args.offline:
        vidu.base_url()
        if not args.dry_run:
            vidu.api_key()
    todo = [(i, p) for i, p in enumerate(plan) if not only or p['id'] in only]
    if args.dry_run:
        for i, p in todo:
            actions = plan_action(p, i, prompt, args.auto_motion)
            print(f'  {p["id"]:6s} 配音 {p["speech"]:5.2f}s → 片段 {p["clip_dur"]:5.2f}s（停顿 {p["gap"]:.2f}s）')
            for a in actions:
                t0, t1 = a['time_range']
                print(f'      {t0}–{t1}s  {a["text"]}')
        print('（--dry-run：没有上传、没有调用接口、没有写文件）')
        return

    image_sha = sha256(image)
    image_data = data_uri(image, 'image')
    outputs = []
    for i, p in todo:
        try:
            raw = process_line(p, i, project=project, image=image, image_sha=image_sha,
                               image_data=image_data, resolution=resolution, prompt=prompt,
                               auto_motion=args.auto_motion, args=args)
        except (RuntimeError, OSError, ValueError, subprocess.CalledProcessError) as e:
            raise SystemExit(f'{p["id"]}：{vidu.safe_message(e)}') from None
        out_clip = project / 'public' / 'clips' / f'{p["id"]}.mp4'
        mux_clip(raw, project / 'voice' / f'{p["id"]}.wav', out_clip, p['clip_dur'], fps=24)
        outputs.append(out_clip)
        print(f'  {p["id"]} → {out_clip.relative_to(project)}（{p["clip_dur"]:.2f}s）')
    print(f'写好 {len(outputs)} 段口播视频 → {project / "public" / "clips"}')
    if not args.no_timeline:
        build_timeline.write_timeline(project, args.tail)
    print('下一步：写 scenes.py → python3 story_core.py timeline.json scenes.py → 渲染')


if __name__ == '__main__':
    main()
