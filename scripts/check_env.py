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
    whisper_cli = shutil.which("whisper")

    result: Dict[str, Any] = {
        "python": sys.version.split()[0],
        "ffmpeg": {
            "installed": bool(ffmpeg_path and ffprobe_path),
            "path": ffmpeg_path,
            "version": run_version([ffmpeg_path, "-version"]) if ffmpeg_path else None,
        },
        "whisper": {
            "installed": bool(has_faster_whisper),
            "faster_whisper": has_faster_whisper,
            "openai_whisper_legacy": has_openai_whisper,
            "whisper_cli": whisper_cli,
            "cuda_available": detect_cuda(),
            "recommended_engine": "faster-whisper",
            "recommended_model": "large-v3",
        },
        "node": {
            "installed": bool(node_path and npm_path),
            "node_path": node_path,
            "node_version": run_version([node_path, "-v"]) if node_path else None,
            "npm_version": run_version([npm_path, "-v"]) if npm_path else None,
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
    if not has_faster_whisper:
        missing.append(
            {
                "name": "faster-whisper",
                "install_cmd": "pip install faster-whisper",
                "summary": (
                    "一步到位安装目前精度最高、带内置静音检测（Silero VAD）的本地离线语音识别引擎 "
                    "faster-whisper + large-v3 旗舰模型（开源免费、视频绝不上传云端；"
                    "比旧版 openai-whisper 纯 CPU 快 3～4 倍且切点更精准；首次下载模型约 3GB，之后永久离线复用）。"
                ),
            }
        )
    if not result["node"]["installed"]:
        missing.append(
            {
                "name": "node",
                "summary": "开源免费 JavaScript 运行时，用于第 3/4 步 Remotion 动效视频渲染，安装包约 30MB。",
            }
        )

    result["missing"] = missing
    result["all_ready"] = len(missing) == 0

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
