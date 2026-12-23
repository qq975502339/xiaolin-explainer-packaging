#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 script.json + voice/timeline.json（temp_voice.py 产物）转成 xiaolin 的 timeline.json。

  python3 scripts/build_timeline.py <工程目录> [--tail 0.4] [--out timeline.json]

规则：
- 每句配音一条 kind:'clip'，src 指向 public/clips/<id>.mp4（gen_host.py 生成）。
- 每句时长 = 这句配音 / 原声片段时长 + 到下一段开口前的停顿；最后一段加 --tail 秒。
- script.json 里某句带 bite 时，那段原声另成一条 kind:'clip'：src 指向 public/clips/bite_<句id>.mp4
  （由 make_bites.py 生成，带原声；多 part 时依次 bite_<句id>_2、_3…），sub 用每 part 的字幕，gain 用该 part 的 dB。
- say/sub 用 script.json 的 text（字幕同文）；词级字时刻写进 chars（相对本句起点），
  story_core 的 S.k() 会优先用它，比按字数插值准。
"""
import argparse
import hashlib
import json
import re
from pathlib import Path


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def file_stamp(path):
    stat = path.stat()
    return [stat.st_size, stat.st_mtime_ns]


def bite_request(project, item):
    src = (project / item['src_file']).resolve()
    return {'src': str(src), 'source_stamp': file_stamp(src), 'in': item['in'],
            'part_dur': item['part_dur'], 'clip_dur': item['clip_dur']}


def bite_current(project, item):
    cache = project / 'voice' / 'bite_cache' / (item['id'] + '.json')
    clip = project / 'public' / 'clips' / (item['id'] + '.mp4')
    try:
        return read_json(cache) == {'request': bite_request(project, item), 'clip_stamp': file_stamp(clip)}
    except (OSError, ValueError):
        return False


def check_bites(project, tail):
    for item in plan_items(project, tail):
        if item['kind'] == 'bite' and not bite_current(project, item):
            raise SystemExit(f"{item['id']}：原声缺失、过期或没有剪口记录，请先运行 make_bites.py 并保持 --tail {tail} 一致")


def plan_items(project, tail=0.4):
    """按绝对时间顺序返回全部片段（句子 + 原声），每项含 clip_dur（含句后停顿）；不检查 mp4 是否存在。"""
    tail = max(0.0, float(tail))
    project = Path(project).resolve()
    script_path = project / 'script.json'
    voice_tl_path = project / 'voice' / 'timeline.json'
    if not script_path.exists():
        raise SystemExit(f'找不到 {script_path}')
    if not voice_tl_path.exists():
        raise SystemExit(f'找不到 {voice_tl_path}：先跑 python3 scripts/temp_voice.py "{script_path}"')
    script = read_json(script_path)
    tl = read_json(voice_tl_path)
    if tl.get('script_sha256') and hashlib.sha256(script_path.read_bytes()).hexdigest() != tl['script_sha256']:
        raise SystemExit('script.json 改过了，配音时间线已过期：先重跑 temp_voice.py，再生成数字人/原声/时间线')
    beats = sorted(tl.get('beats') or [], key=lambda b: float(b['start']))
    if not beats:
        raise SystemExit('voice/timeline.json 里没有 beats：先跑 temp_voice.py')
    by_id = {b['id']: b for b in beats}
    script_lines = script.get('lines', [])
    seen = set()
    for ln in script_lines:
        lid = ln['id']
        if not isinstance(lid, str) or not re.fullmatch(r'[A-Za-z0-9_]+', lid) or lid.startswith('bite_'):
            raise SystemExit(f'句子 id 只能用英文字母、数字、下划线，且不能以 bite_ 开头：{lid!r}')
        if lid in seen:
            raise SystemExit(f'句子 id 重复：{lid}')
        seen.add(lid)
        if lid not in by_id:
            raise SystemExit(f'voice/timeline.json 里没有句子 {lid}：先重跑 temp_voice.py')
    extra = [b['id'] for b in beats if b['id'] not in seen]
    if extra:
        raise SystemExit(f'voice/timeline.json 里有 script.json 没有的句子（{extra}）：先重跑 temp_voice.py')

    items = []
    for ln in script_lines:
        lid = ln['id']
        b = by_id[lid]
        speech = round(float(b['end']) - float(b['start']), 4)
        text = ln.get('text', '')
        chars = [[c, round(max(0.0, min(speech, float(t) - float(b['start']))), 4)] for c, t in (b.get('chars') or [])]
        items.append({'kind': 'line', 'id': lid, 'text': text, 'sub': ln.get('sub', text), 'beat': b,
                      'speech': speech, 'chars': chars, 'start': float(b['start']), 'end': float(b['end'])})
    for ins in sorted(tl.get('inserts') or [], key=lambda x: float(x['start'])):
        parts = sorted(ins.get('parts') or [], key=lambda x: float(x['start']))
        for k, p in enumerate(parts):
            eid = ins['id'] if len(parts) == 1 else f"{ins['id']}_{k + 1}"
            if eid in seen or any(it['id'] == eid for it in items):
                raise SystemExit(f'timeline 片段 id 冲突：{eid}（换一个句子 id，或让 make_bites 前的 bite 别重名）')
            sub = p.get('sub') or ''
            items.append({'kind': 'bite', 'id': eid, 'text': sub, 'sub': sub, 'chars': [],
                          'src_file': p['src'], 'in': float(p['in']), 'part_dur': float(p['dur']),
                          'gain_db': float(p.get('gain_db') or 0.0), 'insert_id': ins['id'],
                          'start': float(p['start']), 'end': float(p['end'])})
    items.sort(key=lambda x: (x['start'], 0 if x['kind'] == 'line' else 1))
    for i, it in enumerate(items):
        if i and it['start'] < items[i - 1]['end'] - 1e-3:
            raise SystemExit(f"片段重叠：{items[i - 1]['id']} 和 {it['id']}（检查 script.json 的 bite/gap）")
        content = round(it['end'] - it['start'], 4)
        if i + 1 < len(items):
            gap = max(0.0, round(items[i + 1]['start'] - it['end'], 4))
        else:
            gap = tail
        it['content_dur'] = content
        it['gap'] = round(gap, 4)
        it['clip_dur'] = round(content + gap, 4)
    return items


def plan_lines(project, tail=0.4):
    """只要配音句子（gen_host.py 用）：[{id,text,sub,beat,speech,clip_dur,gap,chars}]。"""
    out = []
    for it in plan_items(project, tail):
        if it['kind'] != 'line':
            continue
        out.append({'id': it['id'], 'text': it['text'], 'sub': it['sub'], 'beat': it['beat'],
                    'speech': it['speech'], 'clip_dur': it['clip_dur'], 'gap': it['gap'], 'chars': it['chars']})
    return out


def timeline_entries(project, tail=0.4):
    out = []
    for it in plan_items(project, tail):
        e = {'id': it['id'], 'kind': 'clip', 'src': f"clips/{it['id']}.mp4",
             'tin': 0.0, 'tout': it['clip_dur'], 'dur': it['clip_dur'],
             'say': it['text'], 'sub': it['sub']}
        if it['kind'] == 'line':
            e['chars'] = it['chars']
        else:
            e['gain'] = round(10 ** (it['gain_db'] / 20.0), 4)
        out.append(e)
    return out


def write_timeline(project, tail=0.4, out=None):
    project = Path(project).resolve()
    out = Path(out) if out else project / 'timeline.json'
    if not out.is_absolute():
        out = project / out
    check_bites(project, tail)
    entries = timeline_entries(project, tail)
    missing = []
    for e in entries:
        clip = project / 'public' / e['src']
        if not clip.exists():
            missing.append(f"{clip}  ({'原声 → 先跑 make_bites.py' if e['id'].startswith('bite_') else '配音 → 先跑 gen_host.py'})")
    if missing:
        raise SystemExit('缺少口播/原声视频（也可以把已有 mp4 放到对应位置）：\n  ' + '\n  '.join(missing))
    out.write_text(json.dumps(entries, ensure_ascii=False, indent=1), 'utf-8')
    total = sum(e['dur'] for e in entries)
    print(f'timeline.json 写好：{len(entries)} 段（含原声 {sum(1 for e in entries if e["id"].startswith("bite_"))} 段），总长 {total:.2f}s → {out}')
    print('下一步：python3 story_core.py timeline.json scenes.py')
    return entries


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('project', type=Path)
    ap.add_argument('--tail', type=float, default=0.4, help='最后一段说完后多留几秒（默认 0.4）')
    ap.add_argument('--out', default=None, help='输出路径，默认 <工程>/timeline.json')
    args = ap.parse_args()
    write_timeline(args.project, args.tail, args.out)


if __name__ == '__main__':
    main()
