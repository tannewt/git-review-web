from __future__ import annotations

import argparse
import socket
import webbrowser

from .git_ops import detect_repo_root


def _pick_port(preferred: int | None = None) -> int:
    if preferred:
        return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def main() -> None:
    parser = argparse.ArgumentParser(description="Local browser-based Git diff reviewer")
    parser.add_argument("--port", type=int, default=None, help="Port to bind (default: random free port)")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser")
    args = parser.parse_args()

    try:
        from .server import create_app
    except ModuleNotFoundError as e:
        raise SystemExit("fastapi is not installed. Install dependencies: pip install -e .") from e

    repo_root = detect_repo_root()
    port = _pick_port(args.port)
    app = create_app(repo_root=repo_root)
    token = app.state.app_state.token
    url = f"http://127.0.0.1:{port}/?token={token}"

    if not args.no_browser:
        webbrowser.open(url)

    print(f"git-review-web running at {url}")
    try:
        import uvicorn
    except ModuleNotFoundError as e:
        raise SystemExit("uvicorn is not installed. Install dependencies: pip install -e .") from e
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")


if __name__ == "__main__":
    main()
