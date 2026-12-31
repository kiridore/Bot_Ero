"""本机年报制作入口。示例：python scripts/review_yearbook.py demo"""
import argparse
import sys
import tempfile
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def open_review(plan, run, *, demo=False):
    from scripts.yearbook.desktop import run as show
    from scripts.yearbook.workspace import Workspace

    from tkinter import Tk, messagebox

    root = Tk()
    try:
        while True:
            workspace = Workspace(plan, run, demo=demo)
            try:
                show(root, workspace)
            finally:
                workspace.close()
            if not demo or not messagebox.askyesno("合成演练", "在同一临时工作区重新打开并继续编辑？\n选择“否”将结束并清理本次演练。", parent=root):
                break
            for child in root.winfo_children():
                child.destroy()
    finally:
        root.destroy()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    verify = commands.add_parser("verify", help="对照固定输入与旧索引，创建新批次")
    verify.add_argument("plan", type=Path)
    verify.add_argument("batch", type=Path)
    verify.add_argument("--comparison", type=Path, required=True)
    review = commands.add_parser("open", help="在本机打开已核验批次")
    review.add_argument("plan", type=Path)
    review.add_argument("run", type=Path)
    commands.add_parser("demo", help="仅在临时目录演练，不读取真实配置或聊天")
    args = parser.parse_args()
    if args.mode == "verify":
        from scripts.yearbook.audit import verify

        run = verify(args.plan, args.batch, args.comparison)
        print("新批次：", run)
    elif args.mode == "open":
        open_review(args.plan, args.run)
    else:
        from scripts.yearbook.demo import create_demo

        with tempfile.TemporaryDirectory(prefix="yearbook-demo-") as tmp:
            plan, run = create_demo(Path(tmp))
            open_review(plan, run, demo=True)


if __name__ == "__main__":
    main()
