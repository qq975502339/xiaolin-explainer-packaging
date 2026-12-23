# 视频下载、抽帧、抠像、原声剪口（从 wallstreet-explainer 移植）

四个能力都用同一个素材工具 `scripts/footage.py` 串起来。`yt-dlp` 只有 `search` / `get` 需要；其余只要 ffmpeg / ffprobe（`wave` 还需 numpy）。

> 合规：下载的第三方视频只用于**评论、解读性质的引用**（画面 + 原声片段），每条片必须在 `public/facts.md` / 片尾 CREDITS 写清频道、标题、链接、时间点；优先官方频道、公开许可、自己录屏/拍摄的素材；明令禁止转载或搬运的新闻源不要用。新闻社/图库照片仍按 `research.md` 的规则处理，不因为装了工具就能用。

## 1. 找片、下片、看片

```bash
python3 <skill>/scripts/footage.py search "NVIDIA Blackwell b-roll" -n 8
# 输出：id | 时长 | 频道 | 标题；优先官方频道，其次大媒体纪录片，新闻台只在原声/新闻条本身是证据时用

python3 <skill>/scripts/footage.py get <id或url> -o nvda_gtc
# → footage/nvda_gtc.mp4（≤1080p，mp4）；只下其中一段：--section 01:11:40-01:12:12
# 只要音频：--audio → footage/nvda_gtc.m4a
```

- 需要 yt-dlp：优先环境变量/`.env` 的 `YTDLP_BIN`，其次桌面 `yt-dlp/yt-dlp.exe`，最后 PATH。
- yt-dlp 过 90 天容易被 YouTube 403，先更新；`get` 需要登录/cookies 时在桌面 yt-dlp 目录的 `yt-dlp.conf` 配好（脚本会自动读同目录配置）。
- `--section` 下载的片段偶尔音轨有解码错误，原声一定用 `wave` 检查；坏了就 `--audio` 单独下音频。
- 搜索或下载失败时命令返回非零退出码。下载成功时打印 yt-dlp 返回的最终文件路径，后续步骤使用这个路径。

看片：

```bash
python3 <skill>/scripts/footage.py sheet footage/nvda_gtc.mp4 --step 2 --from 0 --to 120
# → footage/sheets/nvda_gtc_0.jpg：带时间码联系表，一眼挑出每秒画面

python3 <skill>/scripts/footage.py scenes footage/nvda_gtc.mp4 --from 0 --to 120
# → 打印镜头切点秒数；剪出来的入点和出点都要落在同一个镜头内，出点别压在切点上
```

## 2. 裁成 xiaolin 能用的片段（1920×1080 / 24fps）

```bash
python3 <skill>/scripts/footage.py clip footage/nvda_gtc.mp4 71.8 3.2 public/broll/nvda_gtc.mp4 \
  --zoom 1.2 --ax .85 --ay 0 --gain-db 0
```

- 输出固定 1920×1080、24fps、H.264/AAC，直接放进 `public/broll/` 给 `broll` 当视频背景，或放进 `public/clips/` 当原声片段。
- `--zoom` + `--ax/--ay` 放大裁掉台标/角标/下方新闻条；`--ax 1 --ay 0` 保留右上，`--ax 0 --ay 1` 保留左下。
- `--no-audio` 去掉音轨；默认保留原声（`--gain-db` 调整增益）。

## 3. 抽帧（给逐帧抠像或逐帧检查用）

写 `clips.json`：

```json
{
  "out": "frames", "fps": 24,
  "clips": {
    "jensen": ["footage/nvda_gtc.mp4", 59.6, 2.4],
    "jensen_clean": ["footage/nvda_gtc.mp4", 59.6, 2.4, {"zoom": 1.2, "ax": .85, "ay": 0}]
  }
}
```

```bash
python3 <skill>/scripts/footage.py extract clips.json          # 只抽部分：extract clips.json jensen
# → frames/<名>/0001.jpg…（1920×1080、24fps）
# → frames/<名>/meta.json（fps/帧数/源/起点）和 frames/counts.json
```

- 抽帧文件名从 `0001.jpg` 开始，帧率固定 24（和 xiaolin 的 24fps 时间线一致）。
- 只抽需要做抠像的几秒，不要整条片抽帧。

## 4. 逐帧抠像 → `public/cut/<名>/` → `add_cut()`

```bash
python3 <skill>/scripts/matte.py frames/jensen public/cut/jensen --w 1920
# 逐帧去背：public/cut/jensen/0001.png… + box.json（自动裁到人物包围盒，记录 w/h/frames/fps）
# 可选：--from 12 --to 160 只抠一段；--m birefnet-portrait 换模型
# 本机缺该模型时，先用 rembg 的 new_session 下载，matte.py 会提示对应命令。

python3 <skill>/scripts/matte_clean.py public/cut/jensen --cut-left 0.16 --cut-right 0.2
# 可选：修边缘、去掉手/话筒/角标等蹭进来的部分（先只跑一小段看）

python3 <skill>/scripts/matte_despill.py public/cut/jensen public/cut/jensen_dsp --check 2
# 可选：去绿边/蓝边溢色，并收紧边缘
```

分镜里直接叠在图形和无字深色底上（不要压在新闻小字/字幕/画面主体上）：

```python
# scenes.py
sc = Scene('jensen', G('s03').k('黄仁勋', -0.15), bg={'type':'dark'})   # 深色底，无字
add_cut(sc, G('s03').k('黄仁勋', -0.15), 'jensen', x=1320, y=640, w=760, out=G('s03').t1 - 0.2)
# x,y = 抠像中心；w = 目标宽度（高度按 box.json 比例自动算）；out/pre/loop/s/fx/shadow 等照 sc.add 的写法
show(sc, G('s03').k('黄仁勋', -0.15), G('s03').t1 - 0.2, aroll='hide')
```

- `public/cut/<名>/` 里是 PNG 序列；`add_cut` 自动读 `box.json`，返回 `{'w','h','frames','fps','x','y'...}`。
- `x/y` 是场景坐标（默认 1920×1080 中心 960,540）。`w` 指定输出宽度，省略时可用 `s` 指定相对原尺寸的倍率。
- 抠像画面只在深色/纯色无字底上干净；边上有杂边就跑 `matte_clean.py` / `matte_despill.py`。
- 单张静态抠图（不是逐帧）用 `cut_img.py <图> <输出.png> [最长边]`，输出放 `public/props/`，分镜用 `prop(..., noShadow=True)` 或 `photo`。

## 5. 原声剪口：`wave` → `script.json` 的 `bite` → `make_bites.py`

1. 用 `wave` 看 50ms 粒度的响度/峰值，选干净的入点/出点：

```bash
python3 <skill>/scripts/footage.py wave footage/nvda_gtc.mp4 101.2 103.8
#  101.20  rms  -45.2  pk -19.8  ...
#  101.65  rms  -12.1  pk  -4.2  #########
# 入点=开口前 0.05s；出点=最后一个字能量落下去；读到 rms<-75 的“数字静音”会标记，截进去会像断电异响
```

2. 在 `script.json` 对应句子后加 `bite`（`pre` 开口前留白、`post` 原声后停顿；多个 part 依次拼接）：

```json
{"id": "s05", "text": "他的原话是……", "gap": 0.35,
 "bite": {"pre": 0.15, "post": 0.4, "parts": [
   ["footage/nvda_gtc.mp4", 101.60, 1.95, "英伟达会继续投资", 0]
 ]}}
```

  part = `[源文件(相对工程根目录), 入点秒, 时长秒, 字幕, 增益dB]`。源文件要有视频轨和音轨；入点+时长不能超过源片。

3. 配音 → 原声片段 → 配音/数字人 → 分镜时间线：

```bash
python3 <skill>/scripts/temp_voice.py script.json
python3 <skill>/scripts/make_bites.py .                    # → public/clips/bite_s05.mp4（多 part 时 bite_s05_2…）
python3 <skill>/scripts/gen_host.py . --image assets/host/portrait.png   # 自动写 timeline.json（含原声段）
# 不用 gen_host（已有口播片段）时：python3 <skill>/scripts/build_timeline.py .
```

- `make_bites.py` 把每段原声切成 1920×1080 / 24fps mp4，尾部按 `gap` / `post` 补静音+冻结末帧；原声增益写进 timeline 的 `gain`，混音时保留相对增益，其它响度仍由 `mix_audio.py` 归一到目标人声。
- 原声段在 `timeline.json` 里就是 `kind:'clip'`：默认全屏放原片 + 字幕，并用它的原声混音；要“只出原声、画面放图表/文字”，就写一个 `show(sc, G('bite_s05').t0, G('bite_s05').t1, aroll='hide')` 的场景盖住它，声音照放。
- 先跑 `make_bites.py` 再跑 `gen_host.py`（或 `build_timeline.py`）；`gen_host.py` 会自动把原声段排进 `timeline.json`。改了 `bite` 的源/入点/时长后重跑 `temp_voice.py` → `make_bites.py` → `gen_host.py`（没变的数字人句自动复用）。
- 选原声时先判断“是不是必须用原声”：有原声更有冲击力；全是噪音/口音难懂就用字幕转述或 TTS。

## 常见问题

| 现象 | 处理 |
|---|---|
| `search`/`get` 报 403 或要求登录 | 更新 yt-dlp；在桌面 yt-dlp 目录 `yt-dlp.conf` 配 cookies；或手工下载 mp4 放到 `footage/`，后续 `sheet/scenes/clip/extract/wave` 照用 |
| 抽帧/原声截断或最后一句拖尾 | 出点避开镜头切点；用 `wave` 核对句尾；`make_bites.py` 会自动补尾部停顿 |
| 抠像有杂边/缺手/整块背景 | 先看 `box.json` 的框；用 `matte_clean.py` 去边缘，`--m birefnet-portrait` 换模型；手/话筒单独用 `cut_img.py` 静态处理或避开 |
| `add_cut` 找不到文件夹 | 先把 `matte.py` 输出放到 `public/cut/<名>/`（包含 `0001.png…` 和 `box.json`） |
| 原声段没声音/响度不对 | 确认源文件有音轨；`gain` 会叠加在 `mix_audio.py` 的片段归一化之后；用 `finalize.sh` 后的成片复听 |
