#!/usr/bin/env python3
"""
阶段 3A 本地审片回调服务（纯 Python 标准库，零额外依赖）
作用：
1. 在本机 127.0.0.1 多线程托管 `风格与字幕预览.html`（避免浏览器并发请求或预连接阻塞）；
2. 用户在页面选好视觉风格、字幕样式和 BGM 后，直接点击「确认方案，开始渲染全片」；
3. 页面通过 POST /confirm 将完整方案（含真实 bgm_path 与 bgm_volume_db）写入 `preview_selection.json`，
   默认自动退出并唤醒 AI 进入阶段 3B 全片渲染，全程免复制粘贴。
"""

import argparse
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="启动阶段 3A 本地审片页回调服务（点击确认即自动回传给 AI）")
    parser.add_argument("--html", default=".auto-cut-work/风格与字幕预览.html", help="审片预览 HTML 路径（默认 .auto-cut-work/风格与字幕预览.html）")
    parser.add_argument("--out", default=".auto-cut-work/preview_selection.json", help="用户确认后写入的方案 JSON 路径（默认 .auto-cut-work/preview_selection.json）")
    parser.add_argument("--port", type=int, default=18765, help="监听端口（默认 18765，若被占用自动分配空闲端口）")
    parser.add_argument(
        "--keep-alive",
        action="store_true",
        help="确认后保持服务不退出（方便用户在页面反复修改提交；默认确认一次后自动退出唤醒 AI）",
    )
    args = parser.parse_args()

    html_path = Path(args.html).resolve()
    if not html_path.exists():
        raise FileNotFoundError(f"找不到审片页面：{html_path}")
    out_path = Path(args.out).resolve()
    write_lock = threading.Lock()

    class PreviewHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *msg_args) -> None:
            return

        def do_GET(self) -> None:
            clean_path = self.path.split("?", 1)[0]
            if clean_path in ("/", "/index.html"):
                if not html_path.exists():
                    self.send_response(404)
                    self.end_headers()
                    return
                html_bytes = html_path.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html_bytes)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(html_bytes)
            elif clean_path == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
            else:
                self.send_response(404)
                self.end_headers()

        def do_POST(self) -> None:
            clean_path = self.path.split("?", 1)[0]
            if clean_path != "/confirm":
                self.send_response(404)
                self.end_headers()
                return
            length = int(self.headers.get("Content-Length", "0") or "0")
            body = self.rfile.read(length)
            try:
                data = json.loads(body.decode("utf-8"))
            except Exception:
                self.send_response(400)
                self.end_headers()
                return

            with write_lock:
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

            resp = json.dumps({"ok": True, "selection_file": str(out_path)}, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)

            print(
                json.dumps({"confirmed": True, "selection": data, "selection_file": str(out_path)}, ensure_ascii=False),
                flush=True,
            )
            if not args.keep_alive:
                threading.Timer(0.25, self.server.shutdown).start()

    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), PreviewHandler)
    except OSError:
        server = ThreadingHTTPServer(("127.0.0.1", 0), PreviewHandler)
    server.daemon_threads = True
    actual_port = server.server_address[1]
    print(
        json.dumps(
            {
                "url": f"http://127.0.0.1:{actual_port}/",
                "html": str(html_path),
                "selection_file": str(out_path),
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
