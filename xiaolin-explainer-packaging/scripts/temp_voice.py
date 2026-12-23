# -*- coding: utf-8 -*-
"""配音 + 时间线：script.json → voice/<id>.wav + voice/timeline.json

这份时间线只服务配音和数字人生成，不覆盖工程根目录的 timeline.json（那是 story_core 用的分镜时间线）。
配完音、生成完数字人后，用 build_timeline.py 生成 xiaolin 的 timeline.json。

默认使用豆包语音合成 3.0 按量接口（VOLC_SPEECH_API_KEY）；显式写 "tts": "edge" 可用 edge-tts。
配音一律：切首尾静音、原速（不用 atempo 事后加速）。句间停顿只由 gap 决定。
豆包优先用原生字词时间戳，缺失时用 faster-whisper 或有声区间估时。
有正式配音（任何 TTS、克隆音色或真人录音，存成 voice/<id>.final.wav）时自动换上，并用 --asr 重新逐字对齐。

script.json 例：
{
  "tts": "doubao", "voice": "multi_female_tuanzi_v3_uranus_bigtts", "rate": "+0%", "pre": 0.3,
  "lines": [
    {"id": "s01", "text": "今年，光是谷歌、微软、亚马逊、Meta 这四家……", "gap": 0.35},
    {"id": "s02", "text": "10 月金价跌了 6.9%。", "say": "十月金价跌了百分之六点九。", "gap": 0.4}
  ]
}
- tts：'doubao'（默认）或 'edge'
- voice：豆包音色 ID，不写则用 .env 的 ARK_TTS_SPEAKER 或 default
- say：只给 TTS 读的写法（数字、英文怎么念），不改屏上的 text；字时刻始终对齐 text
- pre：开头先空多久再开口（生成 xiaolin timeline 时从第一句开始算，不留这段空白）
- gap：这句说完到下一句开口前的停顿秒数（默认 0.35），会算进本句片段尾部的停顿
- bite：可选，在这句后插原声：{"pre":0.15,"post":0.4,"parts":[["footage/源片.mp4",入点秒,时长秒,"字幕",增益dB]]}；
  配完音跑 make_bites.py 生成 public/clips/bite_<id>.mp4（多 part 时 _2、_3…），详见 references/footage.md

  python3 scripts/temp_voice.py <工程目录>/script.json         # 缺的句子补配音，已有的不重做
  python3 scripts/temp_voice.py <工程目录>/script.json --redo  # 全部重做
  python3 scripts/temp_voice.py <工程目录>/script.json --asr   # 保留有效的豆包字时刻，其余用 faster-whisper 重新对齐
"""
import asyncio
import difflib
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from env_util import load_env
import voice_timing
import volc_media

if len(sys.argv) < 2:
    sys.exit(__doc__)
SP = Path(sys.argv[1]).resolve()
D = SP.parent
load_env(project_dir=D)
script_bytes = SP.read_bytes()
S = json.loads(script_bytes.decode('utf-8-sig'))
REDO, ASR = '--redo' in sys.argv, '--asr' in sys.argv
_voice0 = str(S.get('voice') or '')
PROVIDER = str(S.get('tts') or 'doubao').strip().lower()
if PROVIDER not in ('edge', 'doubao'):
    sys.exit(f"script.json 的 tts 只能是 'edge' 或 'doubao'，现在是 {PROVIDER}")
VOICE = _voice0.strip()
if PROVIDER == 'doubao':
    if not VOICE or VOICE.lower().endswith('neural'):
        VOICE = os.getenv('ARK_TTS_SPEAKER', '').strip() or volc_media.DEFAULT_SPEAKER
    VOICE = volc_media.speaker_id(VOICE)
elif not VOICE or VOICE.endswith('_bigtts') or VOICE.startswith(('zh_female_', 'zh_male_')):
    VOICE = 'zh-CN-YunxiNeural'
RATE = S.get('rate', '+0%')
(D / 'voice').mkdir(exist_ok=True)
TRIM = "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.03"


def dur(f):
    return float(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(f)]))


def lead_silence(f):
    """切掉的开头静音有多长（逐字时间要减掉它）"""
    if f.suffix == '.wav':
        import wave
        with wave.open(str(f), 'rb') as wav:
            frames, rate = wav.getnframes(), wav.getframerate()
        trimmed = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', str(f),
                                           '-af', TRIM, '-f', 's16le', '-'])
        return max(0, frames - len(trimmed) // 2) / rate
    out = subprocess.run(['ffmpeg', '-hide_banner', '-i', str(f), '-af', 'silencedetect=n=-45dB:d=0.02', '-f', 'null', '-'],
                         capture_output=True, text=True, encoding='utf-8', errors='replace').stderr
    for ln in out.splitlines():
        if 'silence_end' in ln and 'silence_start: 0\n' in out.split('silence_end')[0]:
            return max(0.0, float(ln.split('silence_end:')[1].split('|')[0]) - .03)
    return 0.0


async def edge(text, mp3):
    import edge_tts
    words = []
    com = edge_tts.Communicate(text, VOICE, rate=RATE, boundary='WordBoundary')
    with open(mp3, 'wb') as fp:
        async for ch in com.stream():
            if ch['type'] == 'audio':
                fp.write(ch['data'])
            elif ch['type'] == 'WordBoundary':
                words.append([ch['text'], ch['offset'] / 1e7, (ch['offset'] + ch['duration']) / 1e7])
    return words


def char_times(caption, words):
    """把逐词时间对到屏上文字的每个字；对不上的字（标点、写法不同的数字）按前后插值"""
    seq = []
    for w, s, e in words:
        w = w.strip()
        for i, ch in enumerate(w):
            seq.append((ch, s + (e - s) * i / max(1, len(w))))
    a, b = list(caption), [c for c, _ in seq]
    tm = [None] * len(a)
    for blk in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for k in range(blk.size):
            tm[blk.a + k] = seq[blk.b + k][1]
    known = [i for i, x in enumerate(tm) if x is not None]
    for i in range(len(tm)):
        if tm[i] is None:
            p = max([k for k in known if k < i], default=None)
            n = min([k for k in known if k > i], default=None)
            tm[i] = (0 if p is None and n is None else (tm[n] - .12 * (n - i)) if p is None else (tm[p] + .12 * (i - p)) if n is None
                     else tm[p] + (tm[n] - tm[p]) * (i - p) / (n - p))
    for i in range(1, len(tm)):
        tm[i] = max(tm[i], tm[i - 1])
    return [max(0.0, x) for x in tm]


whisper = None


def asr_words(wav):
    global whisper
    if whisper is None:
        from faster_whisper import WhisperModel
        M = os.environ.get('WHISPER_MODEL', 'large-v3')
        try:
            whisper = WhisperModel(M, device='cuda', compute_type='float16')
        except Exception:
            whisper = WhisperModel(M, device='cpu', compute_type='int8')
    segs, _ = whisper.transcribe(str(wav), language='zh', word_timestamps=True)
    return [[w.word, float(w.start), float(w.end)] for s in segs for w in s.words]


def align_words(wav, caption, native=None):
    duration = dur(wav)
    if voice_timing.usable(native, caption, duration):
        return native, 'doubao'
    try:
        words = asr_words(wav)
        if voice_timing.usable(words, caption, duration):
            return words, 'whisper'
        reason = '识别结果缺失或时间不完整'
    except Exception as e:
        reason = type(e).__name__
    print(f'提示：{wav.name} 逐字对齐不可用（{reason}），按有声区间估时。请核对停顿，之后可用 --asr 重新对齐', file=sys.stderr)
    return voice_timing.estimate(wav, caption), 'estimated'


def save_words(path, meta):
    tmp = path.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=1), 'utf-8')
    tmp.replace(path)


t = .15 + S.get('pre', 0.0)
beats, inserts, title = [], [], None
meta_p = D / 'voice' / 'words.json'
meta = json.loads(meta_p.read_text('utf-8')) if meta_p.exists() else {}
for ln in S['lines']:
    lid, text = ln['id'], ln['text']
    wav = D / 'voice' / f'{lid}.wav'
    final = D / 'voice' / f'{lid}.final.wav'
    say = ln.get('say', text)
    src_key = (f"{say}|doubao|{volc_media.TTS_RESOURCE}|{VOICE}|{RATE}" if PROVIDER == 'doubao'
               else f"{say}|{VOICE}|{RATE}|{final.exists()}")
    if final.is_file():
        src_key = 'final|' + hashlib.sha256(final.read_bytes()).hexdigest() + '|' + text
    regenerate = REDO or not wav.exists() or meta.get(lid, {}).get('key') != src_key
    if regenerate:
        if final.exists():                       # 正式配音：只切静音，不变速
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(final), '-af', f'{TRIM},areverse,{TRIM},areverse',
                            '-ar', '48000', '-ac', '1', str(wav)], check=True)
            words, timing = align_words(wav, text)
        elif PROVIDER == 'doubao':
            raw = D / 'voice' / f'{lid}.doubao.wav'
            native = volc_media.synthesize(say, raw, VOICE, RATE)
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(raw), '-af', f'{TRIM},areverse,{TRIM},areverse',
                            '-ar', '48000', '-ac', '1', str(wav)], check=True)
            if native:
                lead = lead_silence(raw)
                native = [[w, max(0, a - lead), b - lead] for w, a, b in native if b > lead]
            words, timing = align_words(wav, text, native)
        else:                                    # 临时配音：edge-tts
            mp3 = D / 'voice' / f'{lid}.edge.mp3'
            words = asyncio.run(edge(say, mp3))
            lead = lead_silence(mp3)
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(mp3), '-af', f'{TRIM},areverse,{TRIM},areverse',
                            '-ar', '48000', '-ac', '1', str(wav)], check=True)
            words = [[w, s - lead, e - lead] for w, s, e in words]
            timing = 'edge'
        meta[lid] = {'key': src_key, 'words': words, 'timing': timing}
    elif meta[lid].get('timing') == 'estimated' and meta[lid].get('caption') != text:
        words, timing = align_words(wav, text) if ASR else (voice_timing.estimate(wav, text), 'estimated')
        meta[lid].update(words=words, timing=timing)
    elif ASR or meta[lid].get('timing') in ('doubao', 'whisper'):
        cached = meta[lid]
        valid = voice_timing.usable(cached.get('words'), text, dur(wav))
        if not valid or (ASR and cached.get('timing') != 'doubao'):
            words, timing = align_words(wav, text)
            if not valid or timing != 'estimated' or cached.get('timing') not in ('edge', 'doubao', 'whisper'):
                cached.update(words=words, timing=timing)
    elif 'timing' not in meta[lid] and (PROVIDER == 'doubao' or final.exists()):
        old = meta[lid]['words']
        duration = dur(wav)
        uniform = [[c, duration * i / len(text), duration * (i + 1) / len(text)]
                   for i, c in enumerate(text) if c.strip()]
        if old == uniform or not voice_timing.usable(old, text, duration):
            words, timing = align_words(wav, text)
            meta[lid].update(words=words, timing=timing)
        else:
            meta[lid]['timing'] = 'whisper'
    if meta[lid].get('timing', 'edge') == 'edge' and say != text and not voice_timing.usable(meta[lid]['words'], text, dur(wav)):
        meta[lid].update(words=voice_timing.estimate(wav, text), timing='estimated')
    meta[lid]['caption'] = text
    if regenerate and PROVIDER == 'doubao' and not final.exists():
        save_words(meta_p, meta)
    d = dur(wav)
    tm = char_times(text, meta[lid]['words'])
    beats.append({'id': lid, 'text': text, 'start': round(t, 4), 'end': round(t + d, 4),
                  'wav': f'voice/{lid}.wav', 'timing': meta[lid].get('timing', 'edge'),
                  'chars': [[c, round(t + min(d, x), 4)] for c, x in zip(text, tm)]})
    t += d + ln.get('gap', .35)
    if 'bite' in ln:                              # 这句后面插原声（保留格式，配数字人时仍按文本行生成）
        bt = ln['bite']
        t += bt.get('pre', .15) - ln.get('gap', .35)
        t0 = t
        parts = []
        for src, a, l, sub, g in bt['parts']:
            parts.append({'src': src, 'in': a, 'dur': l, 'gain_db': g,
                          'start': round(t, 4), 'end': round(t + l, 4), 'sub': sub})
            t += l
        inserts.append({'id': f'bite_{lid}', 'after': lid, 'start': round(t0, 4), 'end': round(t, 4), 'parts': parts})
        t += bt.get('post', .4)
    if S.get('title', {}).get('after') == lid:
        title = {'start': round(t, 4), 'end': round(t + S['title']['len'], 4)}
        t += S['title']['len']
save_words(meta_p, meta)
tl = {'script_sha256': hashlib.sha256(script_bytes).hexdigest(), 'fps': 24, 'duration': round(t + .95, 4),
      'pre': S.get('pre', 0.0), 'title': title, 'beats': beats, 'inserts': inserts}
out = D / 'voice' / 'timeline.json'
out.parent.mkdir(exist_ok=True)
out.write_text(json.dumps(tl, ensure_ascii=False, indent=1), 'utf-8')
for b in beats:
    print(f"{b['id']:6s} {b['start']:7.2f}–{b['end']:6.2f}  {b['text'][:28]}")
for i in inserts:
    print(f"{i['id']:6s} {i['start']:7.2f}–{i['end']:6.2f}  原声 {len(i['parts'])} 段")
print('总长', tl['duration'], '秒；配音时间线 →', out)
