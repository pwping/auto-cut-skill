#!/usr/bin/env python3
"""
阶段 0：检测自动剪辑视频所需的本地环境依赖
检测项：FFmpeg / FFprobe、Whisper (faster-whisper / openai-whisper)、CUDA、Node.js / npm
输出结构化 JSON，供 Agent 判断是否需要引导用户安装。
"""

import importlib.util
import json
import shutil
import subprocess
import sys
from typing import Any, Dict, Optional


def run_version(cmd: list[str]) -> Optional[str]:
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
        )
        if proc.returncode == 0 and proc.stdout:
            return proc.stdout.strip().splitlines()[0]
    except Exception:
        pass
    return None


def detect_cuda() -> bool:
    try:
        import ctranslate2  # type: ignore

        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        pass
    try:
        import torch  # type: ignore

        return bool(torch.cuda.is_available())
    except Exception:
        pass
    return False


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    ffmpeg_path = shutil.which("ffmpeg")
    ffprobe_path = shutil.which("ffprobe")
    node_path = shutil.which("node")
    npm_path = shutil.which("npm")

    has_faster_whisper = importlib.util.find_spec("faster_whisper") is not None
    has_openai_whisper = importlib.util.find_spec("whisper") is not None
    has_pillow = importlib.util.find_spec("PIL") is not None
    whisper_cli = shutil.which("whisper")

    result: Dict[str, Any] = {
        "python": sys.version.split()[0],
        "ffmpeg": {
            "installed": bool(ffmpeg_path and ffprobe_path),
            "path": ffmpeg_path,
            "version": run_version([ffmpeg_path, "-version"]) if ffmpeg_path else None,
        },
        "whisper": {
            "installed": bool(has_faster_whisper or has_openai_whisper or whisper_cli),
            "faster_whisper": has_faster_whisper,
            "openai_whisper": has_openai_whisper,
            "whisper_cli": whisper_cli,
            "cuda_available": detect_cuda(),
            "recommended_engine": "faster-whisper",
            "recommended_model": "medium",
        },
        "node": {
            "installed": bool(node_path and npm_path),
            "node_path": node_path,
            "node_version": run_version([node_path, "-v"]) if node_path else None,
            "npm_version": run_version([npm_path, "-v"]) if npm_path else None,
        },
        "pillow": {
            "installed": has_pillow,
            "recommended": True,
            "install_cmd": "pip install pillow",
            "note": "用于高精度 5%/2% 定位网格、局部放大与渲染前十字准星回绘核验。",
        },
    }

    missing = []
    if not result["ffmpeg"]["installed"]:
        missing.append(
            {
                "name": "ffmpeg",
                "summary": "开源免费音视频剪辑引擎，完全本地运行，体积约 100MB。",
            }
        )
    if not result["whisper"]["installed"]:
        missing.append(
            {
                "name": "whisper-medium",
                "install_cmd": "pip install faster-whisper",
                "summary": (
                    "本地离线语音识别引擎 Whisper（medium 模型，开源免费、视频绝不上传云端，首次下载约 1.5GB 永久离线复用）。"
                    "medium 是中文口播的均衡主力模型：对普通话、中英混杂及口误/停顿切分识别很稳，"
                    "同时在无独显的普通电脑上也能流畅运行，兼顾精度与速度。"
                ),
            }
        )
    if not result["node"]["installed"]:
        missing.append(
            {
                "name": "node",
                "summary": "开源免费 JavaScript 运行时，用于第 3/4 步画面动效与排版渲染，安装包约 30MB。",
            }
        )

    result["missing"] = missing
    result["all_ready"] = len(missing) == 0

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
