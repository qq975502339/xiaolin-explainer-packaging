#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""原声剪口成片：把 script.json 里每句的 bite 源视频切成 xiaolin 能直接用的 1920×1080 / 24fps 片段。

  python3 scripts/make_bites.py <工程目录> [--tail 0.4] [--only bite_s01]

script.json 写法（在对应句子后面插原声；part = [源文件, 入点秒, 时长秒, 字幕, 增益dB]）：
  {"id": "s01", "text": "……", "gap": 0.35,
   "bite": {"pre": 0.15, "post": 0.4, "parts": [
       ["footage/nvda_q.mp4", 101.60, 1.95, "英伟达会继续投资", 0]
   ]}}

- 源文件相对工程根目录（先用 footage.py get 下载，用 footage.py wave 看波形选干净的入点/出点）。
- 输出 public/clips/bite_<句id>.mp4（多 part 时 _2、_3…）：先取源视频这一小段，再补齐到含句后停顿时长（静音+冻结末帧）；
  原声增益写进 timeline 的 gain 字段，混音时按片段增益叠加。之后跑 gen_host.py（自动写 timeline.json）或 build_timeline.py。
- 已有语音句要重跑 gen_host.py 时，因为句子 clip_dur 已扣除原声时间，数字人片段会跟着短一点并复用/重新生成。
"""
import argparse
import json
import subprocess
import tempfile
from pathlib import Path

import build_timeline


def probe(path):
    out = subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type:format=duration', '-of', 'json', str(path)])
    d = json.loads(out)
    types = {s.get('codec_type') for s in d.get('streams', [])}
    try:
        dur = float(d['format']['duration'])
    except (KeyError, TypeError, ValueError):
        dur = 0.0
    return types, dur


def run_bite(project, it, redo=False):
    eid = it['id']
    src = Path(it['src_file'])
    if not src.is_absolute():
        src = project / src
    if not src.exists():
        raise SystemExit(f'{eid}：找不到原声源文件 {src}（先用 footage.py get 下载并写进 script.json 的 bite.parts）')
    src = src.resolve()
    types, sdur = probe(src)
    if 'video' not in types:
        raise SystemExit(f'{eid}：{src.name} 没有视频轨；原声剪口需要带画面的视频源')
    if 'audio' not in types:
        raise SystemExit(f'{eid}：{src.name} 没有音轨，不能作为原声剪口')
    pin, pdur = it['in'], it['part_dur']
    if pin < 0 or pdur <= 0:
        raise SystemExit(f'{eid}：bite 的入点/时长必须为正（当前 {pin}, {pdur}）')
    if pin + pdur > sdur + 0.08:
        raise SystemExit(f'{eid}：bite 区间 {pin:.2f}–{pin + pdur:.2f}s 超出 {src.name} 时长 {sdur:.2f}s（先用 footage.py wave 核对出点）')
    out = project / 'public' / 'clips' / f'{eid}.mp4'
    out.parent.mkdir(parents=True, exist_ok=True)
    clip_dur = it['clip_dur']
    request = build_timeline.bite_request(project, it)
    cache = project / 'voice' / 'bite_cache' / f'{eid}.json'
    if not redo and build_timeline.bite_current(project, it):
        print(f'  {eid}：源文件、入点和时长未变，复用 {out.relative_to(project)}')
        return out
    pad = max(2.0, clip_dur + 1.0)
    vf = (f'[0:v]fps=24,scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,setsar=1,'
          f'tpad=stop_mode=clone:stop_duration={pad:.2f},setpts=PTS-STARTPTS[v]')
    af = '[0:a]aresample=48000,aformat=channel_layouts=stereo,apad,asetpts=PTS-STARTPTS[a]'
    cache.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f'.{eid}-', dir=out.parent) as work:
        tmp = Path(work) / out.name
        subprocess.run([
            'ffmpeg', '-v', 'error', '-y', '-ss', f'{pin:.3f}', '-t', f'{pdur:.3f}', '-i', str(src),
            '-filter_complex', vf + ';' + af, '-map', '[v]', '-map', '[a]',
            '-t', f'{clip_dur:.4f}', '-r', '24', '-c:v', 'libx264', '-preset', 'medium', '-crf', '18',
            '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', str(tmp),
        ], check=True)
        out_types, out_dur = probe(tmp)
        if not {'video', 'audio'} <= out_types or abs(out_dur - clip_dur) > 1 / 24 + .001:
            raise SystemExit(f'{eid}：剪口缺少音视频轨或时长异常，实际 {out_dur:.3f}s，预期 {clip_dur:.3f}s')
        draft = Path(work) / cache.name
        draft.write_text(json.dumps({'request': request, 'clip_stamp': build_timeline.file_stamp(tmp)}, ensure_ascii=False), 'utf-8')
        tmp.replace(out)
        draft.replace(cache)
    print(f'  {eid}：{src.name} {pin:.2f}s 起 {pdur:.2f}s（片段 {clip_dur:.2f}s）→ {out.relative_to(project)}')
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('project', type=Path)
    ap.add_argument('--tail', type=float, default=0.4, help='最后一段后的留白秒数（要和 gen_host/build_timeline 一致，默认 0.4）')
    ap.add_argument('--only', default=None, help='只做这些片段，逗号分隔（如 bite_s01）')
    ap.add_argument('--redo', action='store_true', help='强制重切已有片段')
    args = ap.parse_args()
    project = args.project.resolve()
    items = build_timeline.plan_items(project, args.tail)
    bites = [it for it in items if it['kind'] == 'bite']
    if not bites:
        print('script.json 里没有 bite 原声插段；如果要插原声，按 references/footage.md 在句子后面加 "bite"。')
        return
    only = {x.strip() for x in args.only.split(',') if x.strip()} if args.only else None
    if only:
        unknown = only - {it['id'] for it in bites}
        if unknown:
            ap.error(f'--only 里有不存在的原声片段：{", ".join(sorted(unknown))}')
    print(f'工程：{project}  原声片段 {len(bites)} 段')
    done = [run_bite(project, it, args.redo) for it in bites if not only or it['id'] in only]
    print(f'写好 {len(done)} 段原声视频 → {project / "public" / "clips"}')
    print('下一步：跑 gen_host.py 生成配音数字人（会自动写 timeline.json，含这些原声段）；如果不用 gen_host.py，就跑 build_timeline.py')


if __name__ == '__main__':
    main()
