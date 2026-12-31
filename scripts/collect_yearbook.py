"""封存后在制作机上单独制作收藏册，不上传、不发行。"""
import argparse
import json
import sys
import tempfile
from contextlib import closing
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.prepare_yearbook import checked, require
from scripts.yearbook import production
from scripts.yearbook.catalog import fingerprint
from scripts.yearbook.collection import create
from scripts.yearbook.edition import _origin, _receipt
from scripts.yearbook.release import digest, load, safe_file
from scripts.yearbook.workspace import Workspace


def collect(workspace, version: str, snapshot: Path, sources=None):
    workspace._check()
    state = _receipt(workspace)
    folder, receipt, _, _, _ = _origin(workspace, version)
    data = safe_file(folder, "metrics.json").read_bytes()
    require(digest(data) == receipt["metrics"], "来源核算结果已变化")
    metrics = json.loads(data)
    sealed = load(checked(snapshot))
    workspace = production.book_selection(workspace)
    ctx = production._source(workspace, sources)
    require(metrics["modules"] == production.algorithms() and metrics["sources"] == fingerprint(ctx.sources)
            and metrics["facts_batch"] == ctx.stats["batch"], "请核对正式版的来源、规则与补充依据")
    # 离线重算不生成任何在线图链、游戏原图或传播链接。
    ctx.approved["game"].clear()
    ctx.approved["share"].clear()
    production._materials(ctx, workspace, lambda *_: "", lambda *_: "")
    production.build(ctx)
    require(metrics["facts"]["language_rules"] == ctx.facts["language_rules"], "分词规则与正式版不符")
    directory = checked(folder / "collections")
    directory.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        key = create(ctx, sealed, Path(tmp), version)
        with workspace.store.lock:
            require(state == _receipt(workspace), "选材发生变化，请重新核对")
            target = directory / key
            require(not target.exists(), "目标已存在，不覆盖收藏版")
            (Path(tmp) / key).rename(target)
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("run", type=Path)
    parser.add_argument("snapshot", type=Path, help="封存后仅含同意留言的快照")
    parser.add_argument("--version", required=True, help="来源正式版次")
    parser.add_argument("--sources", type=Path, help="与正式版相同的补充依据 JSON")
    args = parser.parse_args()
    try:
        sources = load(checked(args.sources)) if args.sources else None
        with closing(Workspace(args.plan, args.run)) as workspace:
            path = collect(workspace, args.version, args.snapshot, sources)
    except (KeyError, TypeError, ValueError, OSError):
        parser.exit(1, "未完成，请检查封存同意快照、来源版次、程序与工作台选材状态。\n")
    print("仅制作完成，未发行。请逐页核对排印和收录范围：", path)


if __name__ == "__main__":
    main()
