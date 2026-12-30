#!/usr/bin/env python3
"""
短视频卡点 BGM 程序化多轨合成引擎（纯 Python 标准库 + FFmpeg，零第三方依赖）
设计理念：
1. 专为短视频口播与动效剪辑打造，强调清晰利落的节拍骨架、切分律动、停顿 Break/Drop 卡点爽感；
2. 大模型根据当前口播文案的内容、类别、口吻与视觉风格，自由创作 bgm_score.json 乐谱（不写死风格），
   自主决定 BPM、Swing、和弦进行、16 步卡点鼓组、和弦切分、弹跳 Bass、弹拨动机与音色温暖度；
3. 导出前经 FFmpeg 自动做口播人声频段避让（1.2kHz~3.5kHz 轻微挖坑）、低通润色、轻空间感与响度平衡，
   同时输出 .beats.json 精确节拍时间表，支持无缝循环。
"""

import argparse
import json
import math
import random
import struct
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SAMPLE_RATE = 44100

NOTE_SEMITONES = {
    "C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3,
    "E": 4, "F": 5, "F#": 6, "Gb": 6, "G": 7, "G#": 8,
    "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11,
}


def note_to_midi(note: Any) -> Optional[int]:
    """支持 MIDI 整数（如 60）或音名字符串（如 'C4', 'F#3', 'Bb2'）。"""
    if note is None or note == "" or note == "-":
        return None
    if isinstance(note, (int, float)):
        return int(round(note))
    s = str(note).strip()
    if s.isdigit():
        return int(s)
    if len(s) < 2:
        return None
    if s[1] in ("#", "b"):
        key, oct_s = s[:2], s[2:]
    else:
        key, oct_s = s[:1], s[1:]
    key = key[0].upper() + key[1:]
    if key not in NOTE_SEMITONES:
        return None
    try:
        octave = int(oct_s)
    except ValueError:
        return None
    return (octave + 1) * 12 + NOTE_SEMITONES[key]


def midi_to_freq(midi: int) -> float:
    return 440.0 * (2.0 ** ((midi - 69) / 12.0))


def add_stereo(buf_l: List[float], buf_r: List[float], start_idx: int, sample_l: float, sample_r: float) -> None:
    if 0 <= start_idx < len(buf_l):
        buf_l[start_idx] += sample_l
        buf_r[start_idx] += sample_r


def synth_kick(
    buf_l: List[float],
    buf_r: List[float],
    start_sample: int,
    vel: float = 1.0,
    punch: float = 0.65,
    sub_hz: float = 52.0,
) -> None:
    """扎实有力的现代短视频底鼓（快速音高下扫 + 瞬态敲击）。"""
    dur = 0.24
    n = int(dur * SAMPLE_RATE)
    phase = 0.0
    amp = 0.52 * vel
    for i in range(n):
        idx = start_sample + i
        if idx >= len(buf_l):
            break
        t = i / SAMPLE_RATE
        # 150Hz -> sub_hz 快速指数扫频
        freq = sub_hz + (125.0 + 45.0 * punch) * math.exp(-t * 36.0)
        phase += 2.0 * math.pi * freq / SAMPLE_RATE
        env = math.exp(-t * (11.5 - 3.0 * (1.0 - punch)))
        if i < 40:
            env *= i / 40.0
        click = math.exp(-t * 280.0) * 0.28 * punch * math.sin(2.0 * math.pi * 1650.0 * t)
        val = math.tanh((math.sin(phase) * env + click) * 1.25) * amp
        buf_l[idx] += val
        buf_r[idx] += val


def synth_snare_clap(
    buf_l: List[float],
    buf_r: List[float],
    start_sample: int,
    vel: float = 1.0,
    style: str = "clap",
    rng: Optional[random.Random] = None,
) -> None:
    """清脆利落的反拍卡点（clap / snare / rim）。"""
    r = rng or random.Random(42)
    if style == "rim":
        dur = 0.08
        n = int(dur * SAMPLE_RATE)
        amp = 0.28 * vel
        for i in range(n):
            idx = start_sample + i
            if idx >= len(buf_l):
                break
            t = i / SAMPLE_RATE
            env = math.exp(-t * 55.0)
            tone = math.sin(2.0 * math.pi * 880.0 * t) * 0.6 + math.sin(2.0 * math.pi * 1720.0 * t) * 0.4
            val = tone * env * amp
            buf_l[idx] += val * 0.92
            buf_r[idx] += val * 1.08
        return

    dur = 0.19 if style == "clap" else 0.17
    n = int(dur * SAMPLE_RATE)
    amp = (0.34 if style == "clap" else 0.36) * vel
    lp_prev = 0.0
    hp_prev = 0.0
    prev_in = 0.0
    for i in range(n):
        idx = start_sample + i
        if idx >= len(buf_l):
            break
        t = i / SAMPLE_RATE
        noise = r.uniform(-1.0, 1.0)
        # 简单带通整形：保留 900Hz~5kHz 爽脆质感，避开刺耳极高频
        hp = 0.78 * (hp_prev + noise - prev_in)
        prev_in = noise
        hp_prev = hp
        lp = lp_prev + 0.36 * (hp - lp_prev)
        lp_prev = lp

        if style == "clap":
            # 多重拍手微延迟包络
            burst = (
                math.exp(-((t - 0.000) / 0.009) ** 2) * 0.75
                + math.exp(-((t - 0.011) / 0.009) ** 2) * 0.85
                + math.exp(-((t - 0.022) / 0.012) ** 2) * 1.0
                + math.exp(-max(0.0, t - 0.022) * 20.0) * 0.55
            )
            val = lp * burst * amp
            buf_l[idx] += val * 1.05
            buf_r[idx] += val * 0.95
        else:
            body = math.sin(2.0 * math.pi * (210.0 - 50.0 * min(1.0, t * 20.0)) * t) * math.exp(-t * 28.0)
            snap = lp * math.exp(-t * 24.0)
            val = (body * 0.45 + snap * 0.75) * amp
            buf_l[idx] += val
            buf_r[idx] += val


def synth_hihat(
    buf_l: List[float],
    buf_r: List[float],
    start_sample: int,
    vel: float = 0.7,
    is_open: bool = False,
    pan: float = 0.15,
    rng: Optional[random.Random] = None,
) -> None:
    """推进律动的细碎闭镲 / 开镲 / 沙锤。"""
    r = rng or random.Random(101)
    dur = 0.18 if is_open else 0.055
    n = int(dur * SAMPLE_RATE)
    decay = 14.0 if is_open else 68.0
    amp = (0.14 if is_open else 0.12) * vel
    pan_l = math.cos((pan + 1.0) * math.pi * 0.25)
    pan_r = math.sin((pan + 1.0) * math.pi * 0.25)
    prev = 0.0
    hp_prev = 0.0
    for i in range(n):
        idx = start_sample + i
        if idx >= len(buf_l):
            break
        t = i / SAMPLE_RATE
        white = r.uniform(-1.0, 1.0)
        hp = 0.86 * (hp_prev + white - prev)
        prev = white
        hp_prev = hp
        env = math.exp(-t * decay)
        if i < 20:
            env *= i / 20.0
        val = hp * env * amp
        buf_l[idx] += val * pan_l
        buf_r[idx] += val * pan_r


def synth_bass_note(
    buf_l: List[float],
    buf_r: List[float],
    start_sample: int,
    midi: int,
    dur_sec: float,
    vel: float = 0.85,
    warmth: float = 0.7,
) -> None:
    """紧咬底鼓的圆润弹跳 Bass（基波 + 柔和二次/三次谐波低通）。"""
    freq = midi_to_freq(midi)
    n = int((dur_sec + 0.04) * SAMPLE_RATE)
    amp = 0.34 * vel
    lp = 0.0
    cutoff = 0.08 + 0.14 * (1.0 - warmth)
    for i in range(n):
        idx = start_sample + i
        if idx >= len(buf_l):
            break
        t = i / SAMPLE_RATE
        # 柔和起音 + 弹性衰减
        atk = min(1.0, t / 0.008)
        rel = 1.0 if t < dur_sec else max(0.0, 1.0 - (t - dur_sec) / 0.04)
        env = atk * rel * (0.45 + 0.55 * math.exp(-t * 4.5))
        raw = (
            math.sin(2.0 * math.pi * freq * t) * 0.78
            + math.sin(2.0 * math.pi * freq * 2.0 * t) * 0.22
            + math.sin(2.0 * math.pi * freq * 3.0 * t) * 0.08
        )
        lp += cutoff * (raw - lp)
        val = math.tanh(lp * 1.4) * env * amp
        buf_l[idx] += val
        buf_r[idx] += val


def synth_chord_stab(
    buf_l: List[float],
    buf_r: List[float],
    start_sample: int,
    midis: List[int],
    dur_sec: float,
    vel: float = 0.75,
    warmth: float = 0.72,
    pan: float = 0.0,
) -> None:
    """温暖电钢/Rhodes 风格和弦切分（带轻泛音与立体声微展宽）。"""
    if not midis:
        return
    n = int((dur_sec + 0.14) * SAMPLE_RATE)
    scale_amp = (0.24 * vel) / max(1.0, math.sqrt(len(midis)))
    pan_l = math.cos((pan + 1.0) * math.pi * 0.25)
    pan_r = math.sin((pan + 1.0) * math.pi * 0.25)
    freqs = [midi_to_freq(m) for m in midis]
    for i in range(n):
        idx = start_sample + i
        if idx >= len(buf_l):
            break
        t = i / SAMPLE_RATE
        atk = min(1.0, t / 0.010)
        rel = 1.0 if t < dur_sec else max(0.0, math.exp(-(t - dur_sec) * 18.0))
        env = atk * rel * (0.32 + 0.68 * math.exp(-t * (3.2 + 2.5 * (1.0 - warmth))))
        tine_env = math.exp(-t * 16.0) * (1.0 - warmth * 0.6)
        s_l = 0.0
        s_r = 0.0
        for f_idx, f in enumerate(freqs):
            # 微小失谐制造温暖合唱宽广感
            detune = 1.0 + (f_idx - len(freqs) / 2.0) * 0.0014
            w_l = math.sin(2.0 * math.pi * f * t) + 0.16 * tine_env * math.sin(2.0 * math.pi * f * 3.0 * t)
            w_r = math.sin(2.0 * math.pi * f * detune * t + 0.3) + 0.16 * tine_env * math.sin(2.0 * math.pi * f * 3.0 * t)
            s_l += w_l
            s_r += w_r
        buf_l[idx] += s_l * env * scale_amp * pan_l
        buf_r[idx] += s_r * env * scale_amp * pan_r


def synth_pluck(
    buf_l: List[float],
    buf_r: List[float],
    start_sample: int,
    midi: int,
    vel: float = 0.7,
    bright: float = 0.55,
    pan: float = 0.0,
) -> None:
    """抓耳轻盈的节奏弹拨音（适合旋律动机与科技/国风/轻快卡点）。"""
    freq = midi_to_freq(midi)
    dur = 0.34
    n = int(dur * SAMPLE_RATE)
    amp = 0.20 * vel
    pan_l = math.cos((pan + 1.0) * math.pi * 0.25)
    pan_r = math.sin((pan + 1.0) * math.pi * 0.25)
    for i in range(n):
        idx = start_sample + i
        if idx >= len(buf_l):
            break
        t = i / SAMPLE_RATE
        atk = min(1.0, t / 0.004)
        env = atk * math.exp(-t * 9.5)
        harm = math.exp(-t * 22.0) * bright
        val = (
            math.sin(2.0 * math.pi * freq * t) * 0.72
            + math.sin(2.0 * math.pi * freq * 2.0 * t) * 0.24 * (0.4 + harm)
            + math.sin(2.0 * math.pi * freq * 3.0 * t) * 0.12 * harm
        ) * env * amp
        buf_l[idx] += val * pan_l
        buf_r[idx] += val * pan_r


def synth_pad_bar(
    buf_l: List[float],
    buf_r: List[float],
    start_sample: int,
    midis: List[int],
    bar_sec: float,
    vel: float = 0.35,
) -> None:
    """极克制的低通铺底氛围（只托底不抢节奏与人声）。"""
    if not midis or vel <= 0.01:
        return
    n = int(bar_sec * SAMPLE_RATE)
    scale_amp = (0.11 * vel) / max(1.0, math.sqrt(len(midis)))
    freqs = [midi_to_freq(m) for m in midis]
    for i in range(n):
        idx = start_sample + i
        if idx >= len(buf_l):
            break
        t = i / SAMPLE_RATE
        fade_in = min(1.0, t / 0.22)
        fade_out = min(1.0, max(0.0, (bar_sec - t) / 0.22))
        env = fade_in * fade_out
        s_l = 0.0
        s_r = 0.0
        for f in freqs:
            s_l += math.sin(2.0 * math.pi * f * t)
            s_r += math.sin(2.0 * math.pi * (f * 1.002) * t + 0.5)
        buf_l[idx] += s_l * env * scale_amp
        buf_r[idx] += s_r * env * scale_amp


def parse_step_pattern(pat: Any, steps: int = 16) -> List[float]:
    """支持字符串（如 'x...x..x..x.....' 或 'X.o.x...'）或数值数组（0..1）。"""
    if isinstance(pat, list):
        out = [max(0.0, min(1.0, float(x))) for x in pat[:steps]]
        return out + [0.0] * (steps - len(out))
    s = str(pat or "").replace(" ", "")
    out = []
    for ch in s[:steps]:
        if ch == "X":
            out.append(1.0)
        elif ch in ("x", "1"):
            out.append(0.82)
        elif ch in ("o", "O"):
            out.append(0.55)
        else:
            out.append(0.0)
    return out + [0.0] * (steps - len(out))


def render_score(score: Dict[str, Any]) -> Tuple[List[float], List[float], Dict[str, Any]]:
    bpm = max(65.0, min(160.0, float(score.get("bpm", 112.0))))
    swing = max(0.0, min(0.35, float(score.get("swing", 0.06))))
    bars_total = max(2, int(score.get("bars", 8)))
    seed = int(score.get("seed", 2026))
    rng = random.Random(seed)

    beat_sec = 60.0 / bpm
    step_sec = beat_sec / 4.0  # 16 分音符步进
    bar_sec = beat_sec * 4.0
    total_sec = bar_sec * bars_total
    total_samples = int(round(total_sec * SAMPLE_RATE))

    buf_l = [0.0] * total_samples
    buf_r = [0.0] * total_samples

    mix = score.get("mix") or {}
    kick_gain = float(mix.get("kick", 1.0))
    snare_gain = float(mix.get("snare", 0.9))
    hat_gain = float(mix.get("hihat", 0.75))
    bass_gain = float(mix.get("bass", 0.95))
    chord_gain = float(mix.get("chords", 0.85))
    pluck_gain = float(mix.get("pluck", 0.75))
    pad_gain = float(mix.get("pad", 0.35))
    warmth = max(0.1, min(0.95, float(score.get("warmth", 0.70))))
    punch = max(0.2, min(1.0, float(score.get("punch", 0.70))))
    snare_style = str(score.get("snare_style", "clap"))  # clap | snare | rim

    drums = score.get("drums") or {}
    kick_pat = parse_step_pattern(drums.get("kick", score.get("kick", "X.....x.X...x...")))
    snare_pat = parse_step_pattern(drums.get("snare", score.get("snare", "....X.......X...")))
    hat_pat = parse_step_pattern(drums.get("hihat", score.get("hihat", "x.o.x.o.x.o.x.o.")))
    open_hat_pat = parse_step_pattern(drums.get("open_hat", score.get("open_hat", "..............o.")))

    chord_rhythm = parse_step_pattern(score.get("chord_rhythm", "X..x..x...x...x."))
    bass_rhythm = parse_step_pattern(score.get("bass_rhythm", "X.....x.X..x...."))

    # 停顿卡点小节与步进（例如第 4 小节末尾 2 拍静默停顿，第 5 小节第 1 拍重击 Drop！）
    break_bars = set(int(x) for x in (score.get("break_bars") or []))
    break_from_step = int(score.get("break_from_step", 12))  # 默认在最后 1 拍停顿留白

    progression = score.get("chords") or [
        ["C4", "E4", "G4", "B4"],
        ["A3", "C4", "E4", "G4"],
        ["F3", "A3", "C4", "E4"],
        ["G3", "B3", "D4", "F4"],
    ]
    bass_roots = score.get("bass_notes") or []
    raw_melody = score.get("melody") or []
    melody_bars: List[List[Any]] = []
    melody_events_by_bar: Dict[int, Dict[int, tuple]] = {}
    if isinstance(raw_melody, list) and raw_melody:
        if isinstance(raw_melody[0], dict):
            for ev in raw_melody:
                if not isinstance(ev, dict):
                    continue
                b_i = max(0, int(ev.get("bar", 1)) - 1)
                st_i = int(ev.get("step", 0)) % 16
                vel_i = float(ev.get("vel", 1.0))
                melody_events_by_bar.setdefault(b_i, {})[st_i] = (ev.get("note"), vel_i)
        elif isinstance(raw_melody[0], list):
            melody_bars = raw_melody
        else:
            melody_bars = [raw_melody]

    beat_times: List[float] = []
    bar_times: List[float] = []

    for bar_idx in range(bars_total):
        bar_start_sec = bar_idx * bar_sec
        bar_times.append(round(bar_start_sec, 3))
        for b in range(4):
            beat_times.append(round(bar_start_sec + b * beat_sec, 3))

        raw_chord = progression[bar_idx % len(progression)]
        chord_midis = [m for m in (note_to_midi(x) for x in raw_chord) if m is not None]
        if bass_roots:
            b_midi = note_to_midi(bass_roots[bar_idx % len(bass_roots)])
        else:
            b_midi = (min(chord_midis) - 12) if chord_midis else 45
        if b_midi is not None and b_midi > 52:
            b_midi -= 12

        is_break_bar = (bar_idx + 1) in break_bars

        if pad_gain > 0.02 and chord_midis:
            pad_len = bar_sec * (break_from_step / 16.0) if is_break_bar else bar_sec
            synth_pad_bar(buf_l, buf_r, int(round(bar_start_sec * SAMPLE_RATE)), chord_midis, pad_len, vel=pad_gain)

        melody_steps = melody_bars[bar_idx % len(melody_bars)] if melody_bars else []

        for step in range(16):
            if is_break_bar and step >= break_from_step:
                # 卡点停顿留白（制造下一小节重拍砸入的爽感）
                continue
            swing_offset = (step_sec * swing) if (step % 2 == 1) else 0.0
            t_sec = bar_start_sec + step * step_sec + swing_offset
            s_idx = int(round(t_sec * SAMPLE_RATE))

            # 1. 鼓组
            if kick_pat[step] > 0 and kick_gain > 0:
                synth_kick(buf_l, buf_r, s_idx, vel=kick_pat[step] * kick_gain, punch=punch)
            if snare_pat[step] > 0 and snare_gain > 0:
                synth_snare_clap(buf_l, buf_r, s_idx, vel=snare_pat[step] * snare_gain, style=snare_style, rng=rng)
            if open_hat_pat[step] > 0 and hat_gain > 0:
                synth_hihat(buf_l, buf_r, s_idx, vel=open_hat_pat[step] * hat_gain, is_open=True, pan=0.22, rng=rng)
            elif hat_pat[step] > 0 and hat_gain > 0:
                pan_h = 0.18 if (step % 4 < 2) else -0.14
                synth_hihat(buf_l, buf_r, s_idx, vel=hat_pat[step] * hat_gain, is_open=False, pan=pan_h, rng=rng)

            # 2. 弹跳 Bass
            if bass_rhythm[step] > 0 and b_midi is not None and bass_gain > 0:
                synth_bass_note(buf_l, buf_r, s_idx, b_midi, dur_sec=step_sec * 1.45, vel=bass_rhythm[step] * bass_gain, warmth=warmth)

            # 3. 律动切分和弦
            if chord_rhythm[step] > 0 and chord_midis and chord_gain > 0:
                pan_c = -0.12 if (step % 8 < 4) else 0.12
                synth_chord_stab(buf_l, buf_r, s_idx, chord_midis, dur_sec=step_sec * 1.6, vel=chord_rhythm[step] * chord_gain, warmth=warmth, pan=pan_c)

            # 4. 旋律弹拨
            if pluck_gain > 0:
                m_note = None
                m_vel = pluck_gain
                if bar_idx in melody_events_by_bar and step in melody_events_by_bar[bar_idx]:
                    ev_note, ev_vel = melody_events_by_bar[bar_idx][step]
                    m_note = note_to_midi(ev_note)
                    m_vel = pluck_gain * ev_vel
                elif step < len(melody_steps):
                    m_note = note_to_midi(melody_steps[step])
                if m_note is not None:
                    pan_p = 0.22 if (step % 4 < 2) else -0.22
                    synth_pluck(buf_l, buf_r, s_idx, m_note, vel=m_vel, bright=1.0 - warmth * 0.5, pan=pan_p)

    # 软限幅防削波 + 极短首尾微淡入淡出确保完美无缝循环
    peak = max(1e-6, max(max(abs(x) for x in buf_l), max(abs(x) for x in buf_r)))
    norm = min(1.0, 0.88 / peak)
    fade_n = min(400, total_samples // 10)
    for i in range(total_samples):
        env = 1.0
        if i < fade_n:
            env = i / fade_n
        elif i >= total_samples - fade_n:
            env = (total_samples - 1 - i) / fade_n
        buf_l[i] = math.tanh(buf_l[i] * norm) * env
        buf_r[i] = math.tanh(buf_r[i] * norm) * env

    beats_meta = {
        "title": score.get("title", "AI 定制卡点 BGM"),
        "mood": score.get("mood", ""),
        "bpm": bpm,
        "bars": bars_total,
        "duration_sec": round(total_sec, 3),
        "bar_times_sec": bar_times,
        "beat_times_sec": beat_times,
    }
    return buf_l, buf_r, beats_meta


def write_wav(path: Path, buf_l: List[float], buf_r: List[float]) -> None:
    frames = bytearray()
    for l_s, r_s in zip(buf_l, buf_r):
        li = max(-32767, min(32767, int(round(l_s * 32767.0))))
        ri = max(-32767, min(32767, int(round(r_s * 32767.0))))
        frames += struct.pack("<hh", li, ri)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(bytes(frames))


def master_with_ffmpeg(raw_wav: Path, out_path: Path, vocal_pocket: bool = True) -> None:
    """
    通过 FFmpeg 做母带润色与响度对齐：
    - 削去极低次声 (<35Hz) 与刺耳高频 (>11.5kHz)，保留温暖利落卡点质感；
    - 可选在口播人声核心中频 (1.2kHz~3.5kHz) 微挖 -2.5dB，铺在人声底下极其顺耳；
    - 轻压缩收敛鼓点尖峰 + loudnorm 统一响度至 -15.5 LUFS（与内置商业 BGM 音量一致）；
    - 自动按扩展名封装为高质量 MP3 (192k) 或 48kHz WAV。
    """
    af_parts = [
        "highpass=f=35",
        "lowpass=f=11500",
    ]
    if vocal_pocket:
        af_parts.append("equalizer=f=2200:t=q:w=1.2:g=-2.5")
    af_parts.append("aecho=0.8:0.75:32:0.14")
    af_parts.append("acompressor=threshold=-16dB:ratio=3:attack=8:release=120:makeup=4dB")
    af_parts.append("loudnorm=I=-15.5:TP=-1.5:LRA=9")
    af_parts.append("alimiter=limit=0.871:attack=5:release=60")
    af = ",".join(af_parts)

    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(raw_wav), "-af", af, "-ar", "48000", "-ac", "2"]
    ext = out_path.suffix.lower()
    if ext == ".mp3":
        cmd += ["-c:a", "libmp3lame", "-b:a", "192k"]
    elif ext == ".m4a":
        cmd += ["-c:a", "aac", "-b:a", "192k"]
    else:
        cmd += ["-c:a", "pcm_s16le"]
    cmd.append(str(out_path))
    subprocess.run(cmd, check=True)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="短视频卡点 BGM 程序化多轨合成引擎（纯 Python + FFmpeg）")
    parser.add_argument("score", help="大模型创作的卡点音乐乐谱 JSON 文件路径")
    parser.add_argument("--out", required=True, help="输出音频文件路径（支持 .mp3 / .wav / .m4a）")
    parser.add_argument("--beats-out", default="", help="可选：输出节拍时间表 JSON 路径（默认同名 .beats.json）")
    parser.add_argument("--no-vocal-pocket", action="store_true", help="关闭人声频段微避让 EQ")
    args = parser.parse_args()

    score_path = Path(args.score).resolve()
    if not score_path.exists():
        raise FileNotFoundError(f"找不到乐谱文件：{score_path}")
    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    beats_path = Path(args.beats_out).resolve() if args.beats_out else out_path.with_suffix(".beats.json")

    score = json.loads(score_path.read_text(encoding="utf-8-sig"))
    buf_l, buf_r, beats_meta = render_score(score)

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
        raw_wav = Path(tf.name)
    try:
        write_wav(raw_wav, buf_l, buf_r)
        try:
            master_with_ffmpeg(raw_wav, out_path, vocal_pocket=not args.no_vocal_pocket)
        except Exception:
            # 兜底：若缺少 libmp3lame 等编码器，直接输出 WAV
            if out_path.suffix.lower() != ".wav":
                out_path = out_path.with_suffix(".wav")
            raw_wav.replace(out_path)
    finally:
        if raw_wav.exists():
            raw_wav.unlink(missing_ok=True)

    beats_path.write_text(json.dumps(beats_meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "output_audio": str(out_path),
                "beats_json": str(beats_path),
                "title": beats_meta["title"],
                "bpm": beats_meta["bpm"],
                "bars": beats_meta["bars"],
                "duration_sec": beats_meta["duration_sec"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
