# 配音 + 数字人：从一张人物图和文案到口播成片

没有现成口播视频时，可以用这把闭环从**一张人物正脸/半身照 + 逐句文案**生成整片的口播素材。已有真人口播 mp4 的流程保持不变，直接看 `storyboard-api.md`。

需要两个密钥（写在工程根目录 `.env`，或本 skill 根目录 `.env`；模板见 `.env.example`）：

| 变量 | 用途 |
|---|---|
| `VOLC_SPEECH_API_KEY` | 豆包语音合成 3.0（TTS） |
| `VIDU_API_KEY` | Vidu S3 云端离线数字人 |

`temp_voice.py` 从 `script.json` 所在目录读取工程 `.env`，`gen_host.py` 从传入的工程目录读取。查找顺序是进程环境变量、工程 `.env`、skill 根目录 `.env`。密钥只保存在本机。成片必须保留 `project.json` 的 `brand.label`「AI生成 · 实验作品 · 非本人」标注。

## 文件流

```
script.json（逐句文案；可选 bite 原声，见 footage.md）
   │  python3 scripts/temp_voice.py <工程>/script.json
   ▼
voice/<id>.wav + voice/timeline.json（逐句配音 + 字时刻）
   │  （有 bite 时先：python3 scripts/make_bites.py <工程> → public/clips/bite_*.mp4）
   │  python3 scripts/gen_host.py <工程> --image <人物图> [--dry-run]
   ▼
host_gen/vidu-s3/<id>/clip.mp4（生成缓存，不重复计费）
public/clips/<id>.mp4（1920×1080 / 24fps，带这句配音）
timeline.json（xiaolin 分镜时间线，含精确字时刻 chars + 原声段）
   │  python3 story_core.py timeline.json scenes.py
   ▼
原有流程：审片 → render_chunks.sh → mix_audio.py → finalize.sh → audit.py
```

## 1. 写 script.json

在工程根目录写：

```json
{
  "tts": "doubao",
  "voice": "multi_female_tuanzi_v3_uranus_bigtts",
  "rate": "+0%",
  "lines": [
    {"id": "s01", "text": "打仗了，黄金反而跌？", "gap": 0.35},
    {"id": "s02", "text": "先看利率。", "say": "先看利率。", "gap": 0.5}
  ]
}
```

- `id`：只用英文字母、数字、下划线，全片唯一；分镜里用 `G('s01')` 引用。
- `text`：字幕文本，也是豆包字时刻对齐的文本；`S.k('关键词')` 在 `text` 里找词。
- `say`：可选，只给 TTS 读的写法（例如 `text` 写阿拉伯数字，`say` 写汉字读法）；不写等于 `text`。
- `gap`：这句说完到下一句开口前的停顿秒数（默认 0.35）；这段停顿会包含在本句片段末尾。
- `tts`：`doubao`（默认）或 `edge`（不需要密钥，需要安装 `edge-tts`）；顶层还可写 `pre`、`rate`、`voice`。
- 已有真人/克隆/其它 TTS 配音：每句存成 `voice/<id>.final.wav`，`temp_voice.py` 会自动换上并只切首尾静音。

## 2. 配音

```bash
python3 <skill>/scripts/temp_voice.py <工程>/script.json
# 全部重做：--redo；已有配音重新对齐：--asr
```

产物：

- `voice/<id>.wav`：48k 单声道，切掉首尾静音、保持原速；
- `voice/timeline.json`：每句的起止、`wav`、`chars`（逐字时间，来自豆包原生时间戳；缺失时用 faster-whisper 或按有声区间估时，并打印提示）。

`voice/timeline.json` 只给配音和数字人用，**不会覆盖**工程根目录的 `timeline.json`（那是 `story_core.py` 用的分镜时间线）。

## 3. 生成数字人

先预览每句时长与自动编排的表演动作（不上传、不计费）：

```bash
python3 <skill>/scripts/gen_host.py <工程> --image <工程>/assets/host/portrait.png --dry-run
```

确认后正式生成：

```bash
python3 <skill>/scripts/gen_host.py <工程> --image <工程>/assets/host/portrait.png
```

- 默认用 Vidu S3 云端离线 API，**按句提交**（每句只提交这一句的配音，不生成整条长视频）；分辨率默认 `VIDU_RESOLUTION` 或 `720p`，可加 `--resolution 1080p`。
- 每句的生成视频缓存在 `host_gen/vidu-s3/<id>/clip.mp4`，并带 `meta.json`（形象图、配音、动作、时长摘要）；形象图/配音/参数没变时直接复用，不重复扣费。任务未完成时重跑原命令会续查 `task.json` 里的 `task_id`。
- 生成后自动转成 `public/clips/<id>.mp4`：1920×1080、24fps、H.264 + AAC（配音就是这一句的 TTS wav），并写好工程根目录的 `timeline.json`（包含每句 `chars` 精确字时刻）。
- 常用参数：
  - `--auto-motion`：关掉按台词自动编排的表演时间轴，由 Vidu 自动生成动作；
  - `--prompt "..."`：整片统一的动作描述（不再自动编排）；
  - `--only s01,s03`：只重做/生成指定句子；
  - `--offline`：不调接口，只复用 `host_gen/vidu-s3` 已有视频并重新封装到 `public/clips/`；
  - `--no-timeline`：暂不自动写 `timeline.json`；
  - `--tail 0.4`：最后一句后的留白秒数（写进 `timeline.json`）；
  - `--redo`：强制重做全部句子（可能再次扣费；单句失败请直接重跑原命令，不要轻易 `--redo`）。
- 失败处理：Vidu 明确失败会清掉该句 `task.json`，修正后重跑原命令只会重提未完成的句子；缓存不匹配或形象/配音换了时，相关句子会重新生成。

## 4. 写分镜与时间线

`gen_host.py` 已写好 `timeline.json`，每句是一条 `kind:'clip'`：

```json
{"id":"s01","kind":"clip","src":"clips/s01.mp4","tin":0,"tout":2.75,"dur":2.75,
 "say":"打仗了，黄金反而跌？","sub":"打仗了，黄金反而跌？",
 "chars":[["打",0.0],["仗",0.18],["了",0.32],["，",0.4],["黄",0.56],"..."]}
```

- 每句时长 = 这句配音时长 + 到下一句开口前的停顿；这段停顿已包含在生成视频里（数字人自然闭嘴等待）。
- `say` 和 `sub` 默认都用 `script.json` 的 `text`；要单独改字幕可手动改 `timeline.json` 的 `sub`（重新 `build_timeline.py` 会覆盖）。
- 不需要任何图形场景时，`scenes.py` 只需登记审片帧，未覆盖的片段会自动全屏出镜并带字幕：

  ```python
  # scenes.py（最简）
  KF.append(('opening', G('s01').k('黄金', -0.15)))
  ```

- 正常分镜照 `layouts.md` 写；`S.k('黄金')` 会优先使用 `chars` 里的精确字时刻（TTS 原生字时刻），找不到或没有 `chars` 时退回原来的按字数线性插值。例：`KF.append(('黄金', G('s01').k('黄金', -0.15)))`。

含原声时，每次重跑 temp_voice.py 后都运行 make_bites.py，未变化的剪口会复用。缺失或过期的剪口会阻止生成时间线。各步骤的 --tail 必须一致。

只改了字幕/停顿等文案后要重来：`temp_voice.py` → `gen_host.py`（或 `--offline` 只重封装；配音/形象变了的句子去掉 `--offline` 重新生成）→ `build_timeline.py`（`gen_host.py` 已自动调用，也可手动：`python3 <skill>/scripts/build_timeline.py <工程> [--tail 0.4]`）。

## 5. 渲染、混音、收尾

和已有流程完全一样：

```bash
python3 story_core.py timeline.json scenes.py
<skill>/scripts/render_chunks.sh video.mp4
python3 <skill>/scripts/mix_audio.py timeline.json mix_raw.wav    # 人声从 public/clips/<id>.mp4 里取
<skill>/scripts/finalize.sh video.mp4 mix_raw.wav final.mp4
python3 <skill>/scripts/audit.py video.mp4 72
```

## 边界与注意

- `gen_host.py` 生成的是 16:9 横屏 1920×1080；xiaolin 引擎只支持 1920×1080、24 帧。
- 一张图只驱动同一个人；不要用真实创作者的肖像或声音生成出镜画面后公开发布。
- 数字人只生成画面，字幕由 Remotion 叠；不要在提示词里要字幕/水印。
- 参数与缓存以每句 `host_gen/vidu-s3/<id>/meta.json` 为准；手动替换 `public/clips/<id>.mp4` 不会被缓存识别，下次生成会被覆盖。
- `script.json` 里的 `bite` 原声插段已经支持：按 `references/footage.md` 配好 `"bite": {"parts": [[源文件, 入点, 时长, 字幕, 增益dB]]}`，在 `temp_voice.py` 之后跑 `scripts/make_bites.py .` 生成 `public/clips/bite_<句id>.mp4`，再跑 `gen_host.py` 自动写进 `timeline.json`（多 part 时是 `bite_<句id>_2`…）。生成过的数字人句会复用缓存；改了 `bite` 后 `gen_host.py` 会按新时长重新封装对应片段。`title` 字段仍不会进入 xiaolin timeline，片名/章节按 xiaolin 自己的 `card`/`broll` 分镜写法处理。
