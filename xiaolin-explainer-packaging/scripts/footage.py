# -*- coding: utf-8 -*-
"""素材工具（xiaolin 版）：找片 → 下片 → 看片 → 挑入点 → 裁成 b-roll / 抽帧 / 看原声波形。

  python footage.py search "NVIDIA Blackwell b-roll" [-n 8]        # YouTube 搜索：id | 时长 | 频道 | 标题（优先官方频道）
  python footage.py get <id或url> [--section 01:11:40-01:12:12] [--audio] [-o 名字]   # 下载 1080p 到 footage/<名字>.mp4
  python footage.py sheet <视频> [--step 2] [--from 0 --to 60]      # 带时间码的联系表 → footage/sheets/<名>.jpg
  python footage.py scenes <视频> [--from 0 --to 60] [--th .3]      # 镜头切点：入点出点都要落在同一个镜头里
  python footage.py clip <视频> <起秒> <时长> <输出.mp4> [--zoom 1.2 --ax .5 --ay .5] [--gain-db 0] [--no-audio]
                                                     # 剪一段 1920×1080 / 24fps mp4（通常放 public/broll/ 或 public/clips/）
  python footage.py extract clips.json [名字…]                      # 抽 24fps 帧序列到 frames/<名>/0001.jpg，供 matte 抠像
  python footage.py wave <音频或视频> <起秒> <止秒>                 # 每 50ms 的响度/峰值：找原声开口、句尾、数字静音、爆音

clips.json（抽帧，默认 24fps、1920×1080）：
  {"out": "frames", "fps": 24, "clips": {"jensen_gtc": ["footage/jensen_gtc.mp4", 59.6, 2.4],
                                         "bite": ["footage/bite.mp4", 101.6, 1.95, {"zoom": 1.2, "ax": .85, "ay": 0}]}}
  zoom/ax/ay：放大裁掉台标或角标，ax/ay 是保留的锚点（0 左/上，1 右/下）。
  抽完帧目录同时写 frames/counts.json 和 frames/<名>/meta.json（fps/帧数），matte.py 会读。

原声剪口：先 `wave` 看波形，把选好的源文件和 `[源文件, 入点秒, 时长秒, 字幕, 增益dB]` 写进 script.json 的 bite（见 references/footage.md），再跑 temp_voice.py + make_bites.py。

踩过的坑：
- yt-dlp 过 90 天就会被 YouTube 403，先更新 yt-dlp。
- --section 下载的片段偶尔音轨有解码错误（aac decode_band_types），原声一定用 wave 查一遍；坏了就 --audio 单独再下。
- Whisper 给的词时间会提前或推后零点几秒，原声入点出点以 wave 为准：开口前留 0.05 秒，句尾等最后一个字能量落下去。
- 原片里可能有一段数字静音（-80dB 以下），截进去会突然“断电”，听着像异响。
- 抽帧出点别压在镜头切点上，最后一帧会露出下一个镜头。

仅搜索和下载需要 yt-dlp：优先 YTDLP_BIN，其次桌面 yt-dlp 文件夹，最后查 PATH。
"""
import json
import os
import shutil
import tempfile
import subprocess
import sys
from pathlib import Path

from env_util import load_env

load_env()


def ytdlp():
    """桌面文件夹里的 exe 会自动读同目录的 yt-dlp.conf（cookies、js-runtimes）。"""
    cand = os.environ.get('YTDLP_BIN')
    if cand and Path(cand).is_file():
        return cand
    desktop = Path.home() / 'Desktop' / 'yt-dlp' / 'yt-dlp.exe'
    if desktop.is_file():
        return str(desktop)
    found = shutil.which('yt-dlp')
    if found:
        return found
    sys.exit('找不到 yt-dlp：把 yt-dlp.exe 放到桌面 yt-dlp 文件夹，或在 .env / 环境变量里写 YTDLP_BIN')


def run(cmd, **kw):
    return subprocess.run(cmd, **kw)


def analyze(command):
    result = subprocess.run(command, capture_output=True, text=True, errors='replace')
    if result.returncode:
        sys.exit(f'FFmpeg 分析失败：{result.stderr.strip()[-800:]}')
    return result.stderr


def ffdur(f):
    return float(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(f)]))


def has_audio(f):
    return bool(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'a:0', '-show_entries', 'stream=codec_type', '-of', 'csv=p=0', str(f)], capture_output=True, text=True).stdout.strip())


def opt(name, default=None, cast=str):
    a = sys.argv
    return cast(a[a.index(name) + 1]) if name in a else default


cmd = sys.argv[1] if len(sys.argv) > 1 else ''
if cmd == 'search':
    q, n = sys.argv[2], opt('-n', 8, int)
    result = run([ytdlp(), '--flat-playlist', '--encoding', 'utf-8', '--no-warnings', '--print', '%(id)s | %(duration_string)s | %(channel)s | %(title)s', f'ytsearch{n}:{q}'])
    sys.exit(result.returncode)
elif cmd == 'get':
    vid = sys.argv[2]
    url = vid if vid.startswith('http') else f'https://www.youtube.com/watch?v={vid}'
    name = opt('-o', vid if not vid.startswith('http') else 'clip')
    out = Path(name)
    if not out.suffix:
        out = out.with_suffix('.mp3' if '--audio' in sys.argv else '.mp4')
    if len(out.parts) == 1:
        out = Path('footage') / out
    out.parent.mkdir(parents=True, exist_ok=True)
    fmt = ('bestaudio[ext=m4a]/bestaudio' if '--audio' in sys.argv
           else 'bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=?1080]')
    # 桌面端 yt-dlp.conf 里可能写了 --merge-output-format mkv：这里显式改回 mp4
    c = [ytdlp(), '-f', fmt, '--merge-output-format', 'mp4', '-o', str(out.with_suffix('.%(ext)s')),
         '--no-playlist', '--no-warnings', '--no-simulate', '--encoding', 'utf-8', '--print', 'after_move:filepath']
    if opt('--section'):
        c += ['--download-sections', '*' + opt('--section')]
    result = run(c + [url], stdout=subprocess.PIPE, encoding='utf-8')
    if result.returncode:
        sys.exit(result.returncode)
    reported = result.stdout.splitlines()
    done = Path(reported[-1]) if reported else out
    if not reported or not done.is_file() or not done.stat().st_size:
        sys.exit(f'下载未生成可用文件：{out}')
    print('下载 →', done)
elif cmd == 'sheet':
    f = Path(sys.argv[2])
    a, b = opt('--from', 0.0, float), opt('--to', None, float)
    d = (b if b is not None else ffdur(f)) - a
    step = opt('--step', max(1.0, round(d / 48, 1)), float)
    if a < 0 or d <= 0 or step <= 0:
        sys.exit('联系表区间和步长必须大于零')
    n = int(d / step) + 1
    cols = 8
    rows = (n + cols - 1) // cols
    Path('footage/sheets').mkdir(parents=True, exist_ok=True)
    out = Path('footage/sheets') / f'{f.stem}_{int(a)}.jpg'
    with tempfile.TemporaryDirectory(dir=out.parent) as work:
        tmp = Path(work) / out.name
        font_opt = ''
        if os.name == 'nt':
            for fp in ('C:/Windows/Fonts/arial.ttf', 'C:/Windows/Fonts/consola.ttf', 'C:/Windows/Fonts/msyh.ttc'):
                if Path(fp).is_file():
                    font_opt = "fontfile='" + fp.replace(':', '\\:') + "':"
                    break
        analyze(['ffmpeg', '-v', 'error', '-y', '-ss', str(a), '-t', str(d), '-i', str(f), '-vf',
                 f"fps=1/{step},scale=320:-2,drawtext={font_opt}text='%{{pts\\:hms}}':x=4:y=4:fontsize=18:fontcolor=yellow:box=1:boxcolor=black@0.6,tile={cols}x{rows}",
                 '-frames:v', '1', str(tmp)])
        if not tmp.is_file() or not tmp.stat().st_size:
            sys.exit('未生成联系表，请检查时间范围和视频轨')
        tmp.replace(out)
    print(out, f'（图上的时间码 + {a:g} 秒 = 实际时间）')
elif cmd == 'scenes':
    f = sys.argv[2]
    a, b, th = opt('--from', 0.0, float), opt('--to', None, float), opt('--th', .3, float)
    if a < 0 or (b is not None and b <= a):
        sys.exit('镜头分析时间范围无效')
    c = ['ffmpeg', '-hide_banner', '-ss', str(a)] + (['-t', str(b - a)] if b is not None else []) + ['-i', f, '-vf', f"scale=320:-2,select='eq(n,0)+gt(scene,{th})',showinfo", '-an', '-f', 'null', '-']
    err = analyze(c)
    ts = [a + float(x.split('pts_time:')[1].split()[0]) for x in err.splitlines() if 'pts_time:' in x]
    if not ts:
        sys.exit('未读到视频帧，请检查时间范围和视频轨')
    ts = ts[1:]  # 首帧用于确认解码成功，本身不是切点
    print('切点：', ' '.join(f'{t:.2f}' for t in ts) or '（这段里没有切点，是一整个镜头）')
elif cmd == 'clip':
    src, a, d, out = Path(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4]), Path(sys.argv[5])
    if not src.exists():
        sys.exit(f'找不到源视频：{src}')
    z, ax, ay = opt('--zoom', 1.0, float), opt('--ax', .5, float), opt('--ay', .5, float)
    W, H, fps = opt('--w', 1920, int), opt('--h', 1080, int), opt('--fps', 24, int)
    gain = opt('--gain-db', 0.0, float)
    vf = (f'crop=iw/{z}:ih/{z}:(iw-iw/{z})*{ax}:(ih-ih/{z})*{ay},' if z != 1 else '') + \
         f'scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={fps},setsar=1'
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.stem + '.tmp' + out.suffix)
    c = ['ffmpeg', '-v', 'error', '-y', '-ss', f'{a:.3f}', '-t', f'{d:.3f}', '-i', str(src), '-vf', vf]
    if '--no-audio' in sys.argv or not has_audio(src):
        c += ['-an']
    else:
        c += ['-af', f'volume={gain:.2f}dB', '-c:a', 'aac', '-b:a', '192k']
    c += ['-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-pix_fmt', 'yuv420p', '-r', str(fps), '-movflags', '+faststart', str(tmp)]
    run(c, check=True)
    tmp.replace(out)
    actual = ffdur(out)
    print(f'{out}：{actual:.3f}s（要求 {d:.3f}s）')
elif cmd == 'extract':
    cfg_path = Path(sys.argv[2])
    cfg = json.loads(cfg_path.read_text('utf-8'))
    base = cfg_path.parent
    out = Path(cfg.get('out', 'frames'))
    if not out.is_absolute():
        out = base / out
    fps = int(cfg.get('fps', 24))
    only = sys.argv[3:]
    counts = {}
    for name, spec in cfg['clips'].items():
        if only and name not in only:
            continue
        src, t, d = spec[:3]
        o = spec[3] if len(spec) > 3 else {}
        z, ax, ay = o.get('zoom', 1), o.get('ax', .5), o.get('ay', .5)
        dst = out / name
        dst.mkdir(parents=True, exist_ok=True)
        for p in dst.glob('*.jpg'):
            p.unlink()
        vf = (f'crop=iw/{z}:ih/{z}:(iw-iw/{z})*{ax}:(ih-ih/{z})*{ay},' if z != 1 else '') + \
             f'scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,setpts=PTS-STARTPTS,fps={fps}'
        run(['ffmpeg', '-v', 'error', '-y', '-ss', f'{t:.3f}', '-i', str(base / src), '-t', f'{d:.3f}',
             '-vf', vf, '-q:v', '2', str(dst / '%04d.jpg')], check=True)
        n = len(list(dst.glob('*.jpg')))
        counts[name] = n
        (dst / 'meta.json').write_text(json.dumps({'fps': fps, 'frames': n, 'src': src, 'start': t, 'dur': d, 'w': 1920, 'h': 1080}, ensure_ascii=False, indent=1), 'utf-8')
        print(name, n, '帧', f'{n / fps:.2f}s', '→', dst)
    cp = out / 'counts.json'
    old = json.loads(cp.read_text('utf-8')) if cp.exists() else {}
    old.update(counts)
    cp.write_text(json.dumps(old, indent=1), 'utf-8')
elif cmd == 'wave':
    import numpy as np
    f, a, b = sys.argv[2], float(sys.argv[3]), float(sys.argv[4])
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(a), '-t', str(b - a), '-i', f, '-ac', '1', '-ar', '16000', '-f', 's16le', '-'], capture_output=True).stdout
    if not raw:
        sys.exit('没有读到音频：检查源文件是否有音轨、区间是否在时长内')
    x = np.frombuffer(raw, dtype=np.int16).astype(float) / 32768
    w = 800
    for i in range(0, len(x) - w, w):
        s = x[i:i + w]
        r = 20 * np.log10(np.sqrt((s ** 2).mean()) + 1e-9)
        p = 20 * np.log10(np.abs(s).max() + 1e-9)
        tag = '  数字静音' if r < -75 else '  爆音?' if p > -3 else ''
        print(f'{a + i / 16000:7.2f}  rms {r:6.1f}  pk {p:6.1f}  ' + '#' * max(0, int((r + 60) / 2)) + tag)
else:
    print(__doc__)
