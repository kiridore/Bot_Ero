"""只读本地 Git 历史，生成小埃的补充依据。截止北京时间 2026-12-29 17:26:34。"""
import argparse
import json
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.prepare_yearbook import CN, checked, disjoint, require
from scripts.yearbook.bot_book import _git, scan_history
from scripts.yearbook.release import display

CUTOFF_MS = int(datetime(2026, 12, 29, 17, 26, 34, tzinfo=CN).timestamp() * 1000)
_MODULES = {'根目录': '顶层程序', 'core': '核心', 'webapp': '社区网站', 'plugins': '插件',
            'scripts': '脚本', 'openspec': '规格工具', 'lib': '客户端程序'}


def _menu(text: str) -> str:
    # 只移除明确的地址。旧菜单还有站内相对链接；其他疑似路径、账号或程序片段整份弃用。
    text = re.sub(r'https?://[^\s）)]+|/profile/trpg\b', '〔链接略〕', text, flags=re.I)
    text = re.sub(r'\b(20\d\d)-(\d\d)-(\d\d) (?=\d\d:\d\d)', r'\1年\2月\3日 ', text)
    if '菜单' not in text and not re.search(r'(?m)^/[\u4e00-\u9fff]+', text):
        return ''
    try:
        display(text, {})
    except ValueError:
        return ''
    # 已核对的时间、骰点示例和角色字段也包含路径或代码标点，只在检查时略过。
    check = re.sub(r'\b\d{1,2}:\d\d\b|\+-\*/\(\)|空=D100|/COC/DND|hp/ac/', '', text)
    if (re.search(r'@(?!用户|人|全体| 他人)|\d{5}|//|\w\.\w|\.[./]|/[a-zA-Z0-9_.-]+/|[a-zA-Z]/[a-zA-Z]', check)
            or re.search(r'''[:\\`"'{}();=~]|\b(?:def|import|from|class|return|const|var|let)\s''', check)):
        return ''
    return text


def _sanitize(data: dict) -> None:
    for snapshot in (data['first'], data['last']):
        if snapshot:
            modules = Counter()
            for key, count in snapshot['modules'].items():
                modules[_MODULES.get(key, '其他')] += count
            snapshot['modules'] = dict(modules)
    for row in [*data['versions'], *data['menus']]:
        if not re.fullmatch(r'\d{1,4}(?:\.\d{1,4}){0,2}(?:\+\d{1,4})?', row['version']):
            row['version'] = ''
    for row in data['menus']:
        row['menu'] = _menu(row['menu'])
    data['menus'] = [row for row in data['menus'] if row['menu']]


def generate(repo: Path, output: Path, app_repo: Path | None = None, cutoff_ms: int = CUTOFF_MS) -> None:
    require(CUTOFF_MS <= cutoff_ms < CUTOFF_MS + 1000, '仅支持北京时间 2026-12-29 17:26:34 这一秒')
    repo, output = checked(repo), checked(output)
    require(output.suffix.lower() == '.json' and output.parent.is_dir(), '请在已有私有目录指定新 JSON 文件')
    require(not output.exists(), '输出已存在，不能覆盖')
    disjoint(output, Path(__file__).resolve().parents[1])
    if app_repo is None:
        disjoint(output, repo)
    else:
        app_repo = checked(app_repo)
        disjoint(output, repo, app_repo)
        common = [_git(p, 'rev-parse', '--path-format=absolute', '--git-common-dir') for p in (repo, app_repo)]
        require(common[0] != common[1], '客户端须为独立仓库，不能复用主仓工作树')
    history = scan_history(repo, cutoff_ms, app_repo)
    for data in history.values():
        require(data, '指定仓库在截止前没有可核对的快照')
        _sanitize(data)
    payload = json.dumps({'bot': {'history': history}}, ensure_ascii=False, indent=2) + '\n'
    with output.open('x', encoding='utf-8') as stream:
        stream.write(payload)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, required=True, help='主仓库根目录')
    parser.add_argument('--app-repo', type=Path, help='可选的独立 App 仓库根目录，不使用子模块')
    parser.add_argument('--output', type=Path, required=True, help='仓外私有目录中不存在的新 JSON 文件')
    parser.add_argument('--cutoff-ms', type=int, default=CUTOFF_MS, help=f'同一秒内的批次截止毫秒，默认 {CUTOFF_MS}')
    args = parser.parse_args()
    try:
        generate(args.repo, args.output, args.app_repo, args.cutoff_ms)
    except subprocess.CalledProcessError:
        parser.error('读取 Git 历史失败，请核实仓库、Git 版本及本地对象是否完整')
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print('已生成补充依据。请核对后在工作台选择，尚未导入或选入任何菜单。')


if __name__ == '__main__':
    main()
