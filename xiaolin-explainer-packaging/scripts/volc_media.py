# -*- coding: utf-8 -*-
"""火山引擎豆包语音合成 3.0 按量接口（只发送语音服务自己的凭据）。

密钥读项目根目录 .env 或 skill 根目录 .env：VOLC_SPEECH_API_KEY。
"""
import base64
import json
import math
import os
import re
import urllib.request
import wave
from http.client import HTTPException
from urllib.error import HTTPError

import env_util

SAMPLE_RATE = 24000
TTS_URL = 'https://voice.cn-beijing.volces.com/api/v3/text-to-speech'
TTS_RESOURCE = 'doubao-seed-tts-3.0'
DEFAULT_SPEAKER = 'multi_female_tuanzi_v3_uranus_bigtts'


def key_for(name):
    key = os.environ.get(name, '').strip()
    if not key:
        for p in env_util.env_paths():
            key = env_util.parse_env(p).get(name, '').strip()
            if key:
                break
    if not key:
        raise RuntimeError(f'请在项目根目录或 skill 根目录的 .env 配置 {name}')
    if not re.fullmatch(r'[!-~]+', key):
        raise RuntimeError(f'{name} 格式无效')
    return key


def _request(url, payload):
    # 密钥只加在精确匹配的生成端点，不随重定向转发。
    if not re.fullmatch(re.escape(TTS_URL) + r'/[a-zA-Z0-9_-]+/streaming', url):
        raise ValueError('火山语音接口地址不匹配')
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={'Content-Type': 'application/json'})
    req.add_unredirected_header('X-Api-Key', key_for('VOLC_SPEECH_API_KEY'))
    try:
        return urllib.request.urlopen(req, timeout=240)
    except HTTPError as error:
        error.close()
        raise RuntimeError(f'TTS 3.0 HTTP {error.code}，请检查请求参数、权限或用量') from None
    except (OSError, HTTPException) as error:
        raise RuntimeError(f'火山 TTS 服务连接异常（{type(error).__name__}）') from None


def _events(response):
    for raw in response:
        if not raw.strip():
            continue
        try:
            obj = json.loads(raw)
        except ValueError:
            raise RuntimeError('TTS 3.0 返回无效 JSON') from None
        event = obj.get('event') if isinstance(obj, dict) else None
        if event == 'final':
            if obj.get('reason') != 'TTS_STREAM_FINAL_REASON_CLOSED' or obj.get('is_final') is not True:
                raise RuntimeError('TTS 3.0 异常结束')
            return
        if event == 'error':
            raise RuntimeError('TTS 3.0 合成失败，请检查语音密钥、音色和用量')
        if event == 'ready':
            continue
        if event not in ('audio', 'alignment'):
            raise RuntimeError('未知 TTS 3.0 事件')
        yield obj
    raise RuntimeError('TTS 3.0 音频流不完整，缺少 final')


def speech_rate(rate):
    try:
        value = int(str(rate).strip().removesuffix('%') or '0')
    except ValueError:
        raise SystemExit('语速请写成 +10% 或 -5% 等整数百分比') from None
    if not -50 <= value <= 100:
        raise SystemExit('豆包语速须在 -50% 到 +100% 之间')
    return value


def speaker_id(voice):
    if not re.fullmatch(r'[a-zA-Z0-9_-]+', voice):
        raise ValueError('无效的 TTS 3.0 音色 ID')
    return voice


def synthesize(text, dst, speaker, rate):
    payload = {
        'text': text, 'model_id': TTS_RESOURCE,
        'output_format': {'format': 'pcm', 'sample_rate': SAMPLE_RATE},
        'voice_settings': {'speed': 1 + speech_rate(rate) / 100},
        'enable_subtitle': True,
    }
    pcm = bytearray()
    stamps = {}
    with _request(f'{TTS_URL}/{speaker_id(speaker)}/streaming', payload) as response:
        for event in _events(response):
            if event['event'] == 'audio':
                try:
                    pcm.extend(base64.b64decode(event.get('audio'), validate=True))
                except (TypeError, ValueError):
                    raise RuntimeError('TTS 3.0 音频数据无效') from None
                continue
            words = event.get('words')
            if not isinstance(words, list):
                continue
            for token in words:
                try:
                    word = token['word'].strip()
                    a, b = float(token['startTime']), float(token['endTime'])
                except (AttributeError, TypeError, KeyError, ValueError, OverflowError):
                    continue
                if word and 0 <= a < b and math.isfinite(b):
                    stamps[a, word] = [word, a, b]
    if not pcm or len(pcm) % 2:
        raise RuntimeError('豆包音频流不完整，未覆盖已有配音')
    with wave.open(str(dst), 'wb') as wav:
        wav.setparams((1, 2, SAMPLE_RATE, 0, 'NONE', ''))
        wav.writeframes(pcm)
    return list(stamps.values())
