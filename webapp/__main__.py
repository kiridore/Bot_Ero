import argparse

import uvicorn

from webapp.gallery.config import DB_PATH, GROUP_ID, HOST, IMAGE_ROOT, ONEBOT_HTTP_URL, PORT


def yearbook_preview_app(host: str, port: int):
    """只在当前进程的应用对象上启用，不通过配置或环境变量传递验收态。"""
    from webapp.app import app
    from webapp.yearbook.preview import validate_preview

    validate_preview(host, port)
    app.state.yearbook_port = port
    app.state.yearbook_preview = True
    return app


def main():
    parser = argparse.ArgumentParser(description="BotEro 打卡图片瀑布流浏览")
    parser.add_argument("--host", default=HOST)
    parser.add_argument("--yearbook-preview", action="store_true", help="仅本机回环验收年度回顾")
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()

    if args.yearbook_preview:
        try:
            app = yearbook_preview_app(args.host, args.port)
        except ValueError as exc:
            parser.error(str(exc))
        uvicorn.run(app, host=args.host, port=args.port, proxy_headers=False, workers=1, access_log=False)
        return

    print(f"数据库: {DB_PATH}")
    print(f"图片目录: {IMAGE_ROOT}")
    print(f"OneBot HTTP: {ONEBOT_HTTP_URL}（群 {GROUP_ID}，用于昵称）")
    print(f"访问: http://{args.host}:{args.port}/")

    uvicorn.run(
        "webapp.app:app",
        host=args.host,
        port=args.port,
        reload=False,
    )


if __name__ == "__main__":
    main()
