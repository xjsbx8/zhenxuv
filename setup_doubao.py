"""Prepare and exercise a local connector. Never change a host application's settings."""
import html
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
CHECK = "请仅调用 zhenxuv 连接器的 frame_tools，action 选 list。返回 visible_count、total_count 和一个工具组名。若没有此连接器请直说，不读取文件或启动脚本。"


def settings():
    if sys.version_info < (3, 11):
        raise RuntimeError("请使用 Python 3.11 或 3.12，并检查程序目录内的 .venv。")
    launcher = ROOT / "doubao_stdio.py"
    for path in (launcher, ROOT / "agent.py", ROOT / "runtime" / "live_media.py",
                 ROOT / "docs" / "doubao-setup.html"):
        if not path.is_file():
            raise FileNotFoundError(f"缺少 {path.name}，请将整个仓库完整解压到本地目录。")
    server = {"command": sys.executable, "args": [str(launcher)]}
    ai = os.getenv("FRAME_AI_PYTHON")
    if ai:
        if not Path(ai).is_absolute() or not Path(ai).is_file():
            raise ValueError("FRAME_AI_PYTHON 无效，请改为有效的 Python 绝对路径或移除此可选变量。")
        server["env"] = {"FRAME_AI_PYTHON": ai}
    return server


def check_media():
    for tool in ("ffmpeg", "ffprobe"):
        local = ROOT / "bin" / (tool + (".exe" if os.name == "nt" else ""))
        path = str(local) if local.is_file() else shutil.which(tool)
        if not path:
            raise RuntimeError(f"缺少 {tool}，请安装 FFmpeg 和 ffprobe 并加入 PATH，或放入帧序 bin 目录。")
        p = subprocess.run([path, "-version"], capture_output=True, timeout=10)
        if p.returncode or tool.encode() not in p.stdout.lower():
            raise RuntimeError(f"{tool} 无法运行，请检查 {path}。")


def probe(server):
    # A new process with no editor state. Never execute an imported config file.
    messages = [
        {"id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                    "clientInfo": {"name": "zhenxuv-local-check", "version": "1"}}},
        {"method": "notifications/initialized", "params": {}},
        {"id": 2, "method": "tools/list", "params": {}},
        {"id": 3, "method": "tools/call", "params": {
            "name": "frame_tools", "arguments": {"action": "list"}}},
    ]
    wire = "".join(json.dumps({"jsonrpc": "2.0", **msg}) + "\n" for msg in messages)
    env = os.environ.copy()
    env.pop("FRAME_AI_PYTHON", None)
    env.update(server.get("env", {}))
    # Use a foreign working directory like a desktop client would.
    p = subprocess.run([server["command"], *server["args"]], env=env,
                       cwd=tempfile.gettempdir(), input=wire.encode(), capture_output=True, timeout=40)
    if p.returncode:
        detail = p.stderr.decode("utf-8", errors="replace").strip().splitlines()
        raise RuntimeError("帧序启动失败，请检查 Python 和解压目录。" + (detail[-1][:260] if detail else ""))
    responses = {}
    for line in p.stdout.splitlines():
        msg = json.loads(line)
        if msg.get("jsonrpc") != "2.0" or "error" in msg:
            raise ValueError("MCP 请求失败，请检查帧序版本和启动环境。")
        if "id" in msg:
            responses[msg["id"]] = msg["result"]
    if not all(i in responses for i in (1, 2, 3)):
        raise ValueError("未收到完整的 MCP 握手、工具列表和调用结果。")
    info = responses[1]["serverInfo"]
    names = [t["name"] for t in responses[2]["tools"]]
    if info["name"] != "zhenxuv" or set(names) != {
        "frame_flash", "frame_tools", "frame_quality", "frame_flow", "frame_status"
    }:
        raise ValueError("服务身份或首屏工具不符合帧序要求。")
    if responses[3].get("isError"):
        raise ValueError("frame_tools 调用失败。")
    data = json.loads(responses[3]["content"][0]["text"])
    if data["visible_count"] != len(names) or data["total_count"] < len(names) or not data["groups"]:
        raise ValueError("工具数量校验失败。")
    return f"帧序 {info['version']} · 首屏 {len(names)} 项 · 共 {data['total_count']} 项"


def fields(server):
    yield "服务器名称", "zhenxuv"
    yield "命令", server["command"]
    yield "参数（只添加一项）", server["args"][0]
    for name, value in server.get("env", {}).items():
        yield "环境变量 " + name, value


def format_page(server, summary):
    def field(label, value):
        return (f'<section><h3>{html.escape(label)}</h3><div><code>{html.escape(value)}</code>'
                '<button type="button">复制</button></div></section>')
    rows = "".join(field(k, v) for k, v in fields(server))
    if "env" not in server:
        rows += "<p>环境变量留空。参数不加引号，路径包含空格也只填一项。</p>"
    template = (ROOT / "docs" / "doubao-setup.html").read_text("utf-8")
    return template.format_map({"summary": html.escape(summary), "rows": rows,
                                "check": field("保存并启用后，在豆包工作新对话发送", CHECK)})


def prepare():
    server = settings()
    check_media()
    summary = probe(server)
    page = format_page(server, summary)
    config = json.dumps({"mcpServers": {"zhenxuv": server}}, indent=2, ensure_ascii=False)
    for name, value in (("zhenxuv.doubao.mcp.json", config), ("zhenxuv.doubao.html", page)):
        with tempfile.NamedTemporaryFile(dir=ROOT, delete=False) as fp:
            temp = Path(fp.name)
        try:
            temp.write_text(value, encoding="utf-8")
            os.replace(temp, ROOT / name)
        finally:
            temp.unlink(missing_ok=True)
    print("本机自检通过 |", summary)
    print("豆包连接状态待确认。请在电脑版新建或编辑同名自定义连接器，选择 STDIO。")
    for label, value in fields(server):
        print(label, "\n" + value)
    if "env" not in server:
        print("环境变量留空。")
    print("不加引号，参数只填一项。保存并启用后在新对话验证。")
    print(CHECK)
    print("离线复制卡", ROOT / "zhenxuv.doubao.html")
    print("客户端有 JSON 导入入口时也可用", ROOT / "zhenxuv.doubao.mcp.json")
    print("只保留一个 zhenxuv 连接器。没有 STDIO 时请检查桌面版本和组织权限。")


if __name__ == "__main__":
    try:
        prepare()
    except subprocess.TimeoutExpired as exc:
        print("自检超时，请检查本机程序是否被阻止。", exc.cmd[0], file=sys.stderr)
        sys.exit(1)
    except PermissionError as exc:
        print("自检未通过，请检查目录写入权限和程序执行权限。", exc, file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        print("自检未通过，请先解决以下问题，不要使用旧配置。", exc, file=sys.stderr)
        sys.exit(1)
