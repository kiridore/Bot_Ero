"""本机年报制作入口。示例：python scripts/review_yearbook.py demo"""
import argparse
from contextlib import closing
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


def run_edition(args):
    from scripts.yearbook import desktop_edition as edition
    from scripts.yearbook.workspace import Workspace

    with closing(Workspace(args.plan, args.run)) as workspace:
        if args.mode in ('compare', 'import'):
            signature, summary, lines = edition.candidate_diff(workspace, args.candidates)
            print(summary, *lines, sep='\n\n')
            if args.mode == 'import':
                if input('输入「确认导入」继续，其他输入取消：').strip() != '确认导入':
                    print('已取消，未导入。')
                    return
                edition.import_reviewed(workspace, args.candidates, signature)
                print('已导入，未自动选入。请在工作台按类别核对，每项只需选一次。')
        else:
            result = edition.run_action(workspace, args.mode, sources=args.sources,
                                        version=args.version, target=args.target)
            print(edition.result_text(args.mode, result))


def main():
    from scripts.yearbook.desktop_edition import ACTIONS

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
    for mode, label in {**ACTIONS, 'compare': '查看导入差异', 'import': '核对差异后导入候选'}.items():
        cmd = commands.add_parser(mode, help=label)
        cmd.add_argument('plan', type=Path, help='私有输入清单')
        cmd.add_argument('run', type=Path, help='已核验批次目录')
        cmd.set_defaults(sources=None, version=None, target=None)
        if mode in ('compare', 'import'):
            cmd.add_argument('candidates', type=Path, help='同批待审文件')
        elif mode == 'export':
            cmd.add_argument('--version', required=True, help='正式版次')
            cmd.add_argument('--target', type=Path, required=True, help='不存在的新目录')
        else:
            cmd.add_argument('--sources', type=Path, help='补充依据 JSON 文件')
    args = parser.parse_args()
    if args.mode == "verify":
        from scripts.yearbook.audit import verify

        run = verify(args.plan, args.batch, args.comparison)
        print("新批次：", run)
    elif args.mode == "open":
        open_review(args.plan, args.run)
    elif args.mode == 'demo':
        from scripts.yearbook.demo import create_demo

        with tempfile.TemporaryDirectory(prefix="yearbook-demo-") as tmp:
            plan, run = create_demo(Path(tmp))
            open_review(plan, run, demo=True)
    else:
        try:
            run_edition(args)
        except (ValueError, OSError, EOFError) as exc:
            parser.error(str(exc) or '未确认，操作取消')


if __name__ == "__main__":
    main()
