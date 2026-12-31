#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""路径 B（16:9 无人出镜）分镜静态预检 + 每镜开/中/末三帧关键帧导出。

用法（在工程根目录运行）：
    python3 <skill>/scripts/check_nohost.py [src/data/shots.json] [timeline.json]
            [--project-dir .] [--triplets keyframes_3x.json] [--json] [--strict]

检查项（任一 ERROR 返回非零退出码）：
  1. opening_wait     切场后超过 1.0s 仍无核心内容元素登场（空框干等）
  2. trailing_dwell   最后一个交互/标注元素出现后停留不足 1.2s（末尾闪退）
  3. slice_order      pie6 扇区入场时间乱序（如主角扇区晚于配角扇区 >1s）
  4. prop_reuse       同一自定义道具（props/...）在超过 3 个场景中重复刷屏
  5. loop_prop_abuse  copies>=3 且 loop=True 的连续飞出粒子全片超过 2 处
  6. missing_asset    分镜引用的 public/ 图片或视频文件不存在
  7. subtitle_overlap 元素中心明显落入字幕区（y 895–965，非底部署名）
"""
import argparse
import collections
import json
import os
import sys
from pathlib import Path

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')


def _read_json(path: Path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def _collect_tree_times(node, out):
    if not isinstance(node, dict):
        return
    if isinstance(node.get('t'), (int, float)):
        out.append(float(node['t']))
    for child in node.get('c') or []:
        _collect_tree_times(child, out)


def _collect_asset_paths(obj, out):
    """Collect relative public/ media paths referenced inside a scene dict."""
    if isinstance(obj, dict):
        is_chart_citation = obj.get('k') in ('paper', 'line6', 'pie6', 'map6')
        for k, v in obj.items():
            if k == 'src' and is_chart_citation:
                continue  # on chart layouts, 'src' is the data citation string, not a file path
            if k in ('src', 'img', 'video', 'icon', 'pic', 'dot', 'alt', 'plate') and isinstance(v, str):
                if v and not v.startswith('tech:') and not v.startswith('http'):
                    out.append(v)
            else:
                _collect_asset_paths(v, out)
    elif isinstance(obj, list):
        for item in obj:
            _collect_asset_paths(item, out)


def _element_content_times(el):
    """Return (first_content_t, all_event_times) for an element."""
    k = el.get('k', '')
    et = float(el.get('t', 0.0))
    ev_times = [et]

    # Ignore screen-layer photo credits at bottom edge
    if k == 'txt' and el.get('layer') == 'screen' and float(el.get('y', 0) or 0) >= 1020:
        return None, []

    if k == 'formula6':
        toks = [float(x['t']) for x in (el.get('toks') or []) if isinstance(x.get('t'), (int, float))]
        hls = [float(h[0]) for h in (el.get('hl') or []) if isinstance(h, (list, tuple)) and h]
        ev_times.extend(toks + hls)
        return (min(toks) if toks else et), ev_times

    if k == 'flow6':
        steps = [float(x['t']) for x in (el.get('steps') or []) if isinstance(x.get('t'), (int, float))]
        loop = el.get('loop')
        if isinstance(loop, dict) and isinstance(loop.get('t'), (int, float)):
            ev_times.append(float(loop['t']))
        ev_times.extend(steps)
        return (min(steps) if steps else et), ev_times

    if k == 'timeline6':
        items = [float(x['t']) for x in (el.get('items') or []) if isinstance(x.get('t'), (int, float))]
        ev_times.extend(items)
        return (min(items) if items else et), ev_times

    if k == 'vs6':
        card_ts = []
        for side in ('a', 'b'):
            sd = el.get(side)
            if isinstance(sd, dict):
                if isinstance(sd.get('t'), (int, float)):
                    card_ts.append(float(sd['t']))
                    ev_times.append(float(sd['t']))
                for pt in sd.get('pts') or []:
                    if isinstance(pt, dict) and isinstance(pt.get('t'), (int, float)):
                        ev_times.append(float(pt['t']))
                row = sd.get('row')
                if isinstance(row, dict) and isinstance(row.get('t'), (int, float)):
                    ev_times.append(float(row['t']))
        return (min(card_ts) if card_ts else et), ev_times

    if k == 'pie6':
        slices = [float(x['t']) for x in (el.get('slices') or []) if isinstance(x.get('t'), (int, float))]
        his = [float(h[0]) for h in (el.get('hi') or []) if isinstance(h, (list, tuple)) and len(h) >= 2 and h[1] != -1]
        ev_times.extend(slices + his)
        return (min(slices) if slices else et), ev_times

    if k == 'tree6':
        ts = []
        _collect_tree_times(el.get('root'), ts)
        ev_times.extend(ts)
        return (min(ts) if ts else et), ev_times

    if k == 'graph6':
        ns = [float(x['t']) for x in (el.get('nodes') or []) if isinstance(x.get('t'), (int, float))]
        es = [float(x['t']) for x in (el.get('edges') or []) if isinstance(x.get('t'), (int, float))]
        ev_times.extend(ns + es)
        return (min(ns) if ns else et), ev_times

    if k == 'map6':
        pts = [float(x['t']) for x in (el.get('pts') or []) if isinstance(x.get('t'), (int, float))]
        his = [float(x['t']) for x in (el.get('hi') or []) if isinstance(x.get('t'), (int, float))]
        ev_times.extend(pts + his)
        return et, ev_times

    if k == 'docpage':
        ms = [float(m['t']) for m in (el.get('marks') or []) if isinstance(m, dict) and isinstance(m.get('t'), (int, float))]
        ev_times.extend(ms)
        return et, ev_times

    if k == 'line6':
        pins = [float(p['t']) for p in (el.get('pins') or []) if isinstance(p, dict) and isinstance(p.get('t'), (int, float))]
        revs = [float(r[0]) for r in (el.get('reveal') or []) if isinstance(r, (list, tuple)) and r]
        ev_times.extend(pins + revs)
        return et, ev_times

    if k == 'stack6':
        grid = el.get('grid')
        if isinstance(grid, dict) and isinstance(grid.get('hiT'), (int, float)):
            ev_times.append(float(grid['hiT']))
        for c in el.get('cols') or []:
            if isinstance(c, dict) and isinstance(c.get('t'), (int, float)):
                ev_times.append(float(c['t']))
        return et, ev_times

    if k == 'bignum':
        if isinstance(el.get('ct'), (int, float)):
            ev_times.append(float(el['ct']))
        return et, ev_times

    return et, ev_times


def check_project(shots_path: Path, timeline_path: Path = None, project_dir: Path = None,
                  max_open_wait: float = 1.0, min_dwell: float = 1.2,
                  max_prop_scenes: int = 3, max_loop_props: int = 2):
    shots = _read_json(shots_path)
    proj = project_dir if project_dir is not None else shots_path.parents[2] if len(shots_path.parents) >= 3 else Path.cwd()
    public_dir = proj / 'public'

    errors = []
    warnings = []

    def add_err(code, scene, msg):
        errors.append({'level': 'ERROR', 'code': code, 'scene': scene, 'message': msg})

    def add_warn(code, scene, msg):
        warnings.append({'level': 'WARN', 'code': code, 'scene': scene, 'message': msg})

    scenes = shots.get('scenes', {})
    blocks = shots.get('blocks', [])
    theme_raw = shots.get('theme', 'finance')
    theme_name = theme_raw.get('name', 'finance') if isinstance(theme_raw, dict) else str(theme_raw)

    prop_scenes = collections.defaultdict(set)
    loop_props = []
    checked_assets = set()

    # Check timeline for overly frequent silent cards if provided
    if timeline_path and timeline_path.is_file():
        tl = _read_json(timeline_path)
        card_ids = [s.get('id', '') for s in tl if s.get('kind') == 'card']
        total_dur = sum(float(s.get('dur', 0)) for s in tl)
        chapter_cards = [cid for cid in card_ids if cid.upper().startswith('CH')]
        if total_dur <= 210 and len(chapter_cards) > 2:
            add_warn('too_many_chapters', '_timeline',
                     f'3 分钟内插入了 {len(chapter_cards)} 张无旁白章节卡 ({chapter_cards})，建议控制在 1–2 张以保持叙事连贯')

    for blk in blocks:
        sname = blk.get('scene')
        if not sname or sname not in scenes:
            continue
        sc = scenes[sname]
        t0, t1 = float(blk['t0']), float(blk['t1'])
        dur = t1 - t0
        bg = sc.get('bg') or {}
        bg_type = bg.get('type', 'dark')
        is_card = bg_type in ('title', 'end')

        if blk.get('aroll', 'hide') != 'hide':
            add_warn('non_nohost_aroll', sname, f'块 aroll={blk.get("aroll")!r}，路径 B 无人模式应全片为 hide')

        # Collect and verify all media asset paths
        assets = []
        _collect_asset_paths(sc, assets)
        for rel in assets:
            if rel.startswith('props/'):
                prop_scenes[rel].add(sname)
            if public_dir.is_dir() and rel not in checked_assets:
                checked_assets.add(rel)
                if not (public_dir / rel).is_file():
                    add_err('missing_asset', sname, f'找不到素材文件: public/{rel}')

        els = sc.get('els') or []
        first_candidates = []
        all_events = []

        for el in els:
            k = el.get('k', '')
            ft, evs = _element_content_times(el)
            if ft is not None:
                # For scenes that have a main layout component alongside a header txt,
                # evaluate layout opening delay separately below; still track earliest content.
                first_candidates.append((k, ft))
            all_events.extend(evs)

            # Check copies + loop particle overuse
            if k == 'prop' and el.get('loop') and int(el.get('copies', 1) or 1) >= 3:
                loop_props.append((sname, el.get('src', ''), int(el.get('copies', 1))))

            # Check Ghibli photographic cutout mismatch warning
            if theme_name == 'ghibli' and k == 'cut':
                add_warn('ghibli_photo_cutout', sname, '吉卜力主题混入真人视频抠像 (cut)，可能破坏水彩画风统一')

            # Check pie6 slice ordering
            if k == 'pie6':
                slices = el.get('slices') or []
                slice_ts = [(i, x.get('l', ''), float(x['t'])) for i, x in enumerate(slices) if isinstance(x.get('t'), (int, float))]
                for i in range(len(slice_ts)):
                    for j in range(i + 1, len(slice_ts)):
                        if slice_ts[i][2] - slice_ts[j][2] > 1.0:
                            add_err('slice_order', sname,
                                    f'pie6 扇区顺序倒挂: 第 {slice_ts[i][0]} 项 "{slice_ts[i][1]}" ({slice_ts[i][2] - t0:.2f}s) 晚于后续项 "{slice_ts[j][1]}" ({slice_ts[j][2] - t0:.2f}s)')
                            break

            # Check vs6 right card excessive empty wait
            if k == 'vs6':
                b = el.get('b')
                if isinstance(b, dict) and isinstance(b.get('t'), (int, float)):
                    b_delay = float(b['t']) - t0
                    if b_delay > 8.0:
                        add_err('opening_wait', sname, f'vs6 右侧卡片空等 {b_delay:.2f}s 才出现（上限 8.0s）')
                    elif b_delay > 5.0:
                        add_warn('vs_right_delay', sname, f'vs6 右侧卡片在入场 {b_delay:.2f}s 后才出现，注意右半屏留白')

            # Check docpage first highlight delay
            if k == 'docpage':
                ms = [float(m['t']) for m in (el.get('marks') or []) if isinstance(m, dict) and isinstance(m.get('t'), (int, float))]
                if ms and (min(ms) - t0) > 4.5:
                    add_warn('doc_highlight_delay', sname, f'docpage 进场 {min(ms) - t0:.2f}s 后才出现首处高亮，前段偏静态')

            # Check subtitle overlap for direct elements
            y = el.get('y')
            if isinstance(y, (int, float)) and el.get('layer') != 'screen':
                if k in ('tag', 'txt', 'stamp', 'meme', 'bubble') and 885 <= float(y) <= 970:
                    add_err('subtitle_overlap', sname, f'{k} 位于 y={y}，会与底部字幕区 (y 905–960) 冲突')
                elif k == 'graph6':
                    gh = float(el.get('h', 800))
                    gy_top = float(y) - gh / 2
                    for nd in el.get('nodes') or []:
                        ny = nd.get('y')
                        if isinstance(ny, (int, float)) and gy_top + float(ny) >= 845:
                            add_err('subtitle_overlap', sname,
                                    f'graph6 节点 "{nd.get("l", "")}" 屏幕位置约 y={gy_top + float(ny):.0f}，贴近/压住字幕区')

        if not is_card and dur >= 2.5:
            # Primary layout opening delay: prefer layout element over standalone header txt
            layout_kinds = {'formula6', 'flow6', 'timeline6', 'vs6', 'pie6', 'tree6', 'graph6', 'map6', 'line6', 'bignum', 'wall', 'paper', 'docpage', 'webshot', 'stack6'}
            layout_ts = [ft for k, ft in first_candidates if k in layout_kinds]
            if layout_ts:
                open_wait = min(layout_ts) - t0
            elif first_candidates:
                open_wait = min(ft for _, ft in first_candidates) - t0
            else:
                open_wait = dur

            if open_wait > max_open_wait:
                add_err('opening_wait', sname,
                        f'场景切入后空等 {open_wait:.2f}s 才出现主内容（上限 {max_open_wait:.1f}s）')

            # Trailing dwell check
            in_scene_events = [ev for ev in all_events if t0 - 0.1 <= ev <= t1 + 0.1]
            if in_scene_events:
                last_ev = max(in_scene_events)
                dwell = t1 - last_ev
                if dwell < min_dwell:
                    add_err('trailing_dwell', sname,
                            f'最后元素/标注出现后仅停留 {dwell:.2f}s 即切场（下限 {min_dwell:.1f}s）')

            # Steady one-way camera & zero-sway checks (prevent seasick back-and-forth motion)
            sway_val = sc.get('sway', 0.5)
            if isinstance(sway_val, (int, float)) and float(sway_val) > 0.1:
                add_err('scene_sway', sname,
                        f'内容场景未关闭默认 3D 摇摆 (sway={sway_val})，会导致文字/图表来回晃动，请传 sway=0')

            cam_keys = sc.get('cam') or []
            for axis, eps in (('x', 20.0), ('y', 20.0), ('s', 0.025)):
                vals = [float(c[axis]) for c in cam_keys if isinstance(c.get(axis), (int, float))]
                dirs = []
                for a, b in zip(vals, vals[1:]):
                    if abs(b - a) >= eps:
                        d_sign = 1 if b > a else -1
                        if not dirs or dirs[-1] != d_sign:
                            dirs.append(d_sign)
                if len(dirs) >= 3:
                    add_err('camera_oscillation', sname,
                            f'镜头 {axis} 轴出现 {len(dirs) - 1} 次方向折返，会导致画面来回晃动，请改为单向慢推')

    # Global prop reuse check
    for prop, sc_set in sorted(prop_scenes.items()):
        if len(sc_set) > max_prop_scenes:
            add_err('prop_reuse', '_global',
                    f'自定义道具 {prop} 在 {len(sc_set)} 个场景重复使用（上限 {max_prop_scenes}）: {sorted(sc_set)}')

    # Global copies+loop particle check
    if len(loop_props) > max_loop_props:
        desc = ', '.join(f'{s}:{p}×{c}' for s, p, c in loop_props)
        add_err('loop_prop_abuse', '_global',
                f'连续飞出粒子 (copies>=3 & loop=True) 全片共 {len(loop_props)} 处（上限 {max_loop_props}）: {desc}')

    return {
        'ok': len(errors) == 0,
        'errors': errors,
        'warnings': warnings,
        'stats': {
            'blocks': len(blocks),
            'theme': theme_name,
            'unique_custom_props': len(prop_scenes),
            'loop_prop_instances': len(loop_props),
        },
    }


def export_triplets(shots_path: Path, out_path: Path, fps: int = 24):
    """Export opening / mid / closing keyframes for every scene into keyframes.json format."""
    shots = _read_json(shots_path)
    scenes = shots.get('scenes', {})
    total_frames = max(1, int(round(float(shots.get('total', 0)) * fps)))
    kfs = []
    for idx, blk in enumerate(shots.get('blocks', [])):
        sname = blk.get('scene') or f'blk{idx:02d}'
        sc = scenes.get(sname, {})
        bg_type = (sc.get('bg') or {}).get('type', 'dark')
        t0, t1 = float(blk['t0']), float(blk['t1'])
        dur = max(0.05, t1 - t0)
        if bg_type in ('title', 'end') or dur <= 3.2:
            ts = [(f'{idx:02d}_{sname}', t0 + dur * 0.55)]
        else:
            ts = [
                (f'{idx:02d}_{sname}_open', t0 + min(0.6, dur * 0.15)),
                (f'{idx:02d}_{sname}_mid', t0 + dur * 0.50),
                (f'{idx:02d}_{sname}_end', max(t0 + 0.25, t1 - 0.35)),
            ]
        for label, sec in ts:
            fr = max(0, min(total_frames - 1, int(round(sec * fps))))
            kfs.append([label, fr])
    out_path.write_text(json.dumps(kfs, ensure_ascii=False, indent=1), encoding='utf-8')
    return kfs


def main(argv=None):
    ap = argparse.ArgumentParser(description='路径 B（16:9 无人出镜）分镜预检与三帧审片导出')
    ap.add_argument('shots', nargs='?', default='src/data/shots.json', help='shots.json 路径')
    ap.add_argument('timeline', nargs='?', default='timeline.json', help='timeline.json 路径（可选）')
    ap.add_argument('--project-dir', default=None, help='工程根目录（默认从 shots.json 推断）')
    ap.add_argument('--triplets', default=None, help='导出每镜开/中/末三帧关键帧 JSON 路径（如 keyframes_3x.json）')
    ap.add_argument('--json', action='store_true', help='以 JSON 格式输出结果')
    ap.add_argument('--strict', action='store_true', help='将 WARN 也视为失败')
    args = ap.parse_args(argv)

    shots_p = Path(args.shots).resolve()
    if not shots_p.is_file():
        print(f'ERROR: 找不到分镜文件 {shots_p}', file=sys.stderr)
        return 2
    tl_p = Path(args.timeline).resolve() if args.timeline and Path(args.timeline).is_file() else None
    proj_p = Path(args.project_dir).resolve() if args.project_dir else None

    report = check_project(shots_p, tl_p, proj_p)
    if args.triplets:
        tp = Path(args.triplets)
        kfs = export_triplets(shots_p, tp)
        report['triplets'] = {'path': str(tp), 'count': len(kfs)}

    passed = report['ok'] and (not args.strict or len(report['warnings']) == 0)
    report['passed'] = passed

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        st = report['stats']
        print(f"[check_nohost] blocks={st['blocks']} theme={st['theme']} "
              f"custom_props={st['unique_custom_props']} loop_props={st['loop_prop_instances']}")
        for e in report['errors']:
            print(f"  ERROR [{e['code']}] {e['scene']}: {e['message']}")
        for w in report['warnings']:
            print(f"  WARN  [{w['code']}] {w['scene']}: {w['message']}")
        if 'triplets' in report:
            print(f"  triplets -> {report['triplets']['path']} ({report['triplets']['count']} frames)")
        print(f"RESULT: {'PASS' if passed else 'FAIL'} ({len(report['errors'])} errors, {len(report['warnings'])} warnings)")
    return 0 if passed else 1


if __name__ == '__main__':
    sys.exit(main())
