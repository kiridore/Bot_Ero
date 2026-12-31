"""制作机窗口与命令行共用的年度操作；不加载站点、配置或 Tk。"""
import hashlib
import json
from pathlib import Path

from scripts.prepare_yearbook import checked, require
from scripts.yearbook.release import digest, load, public_image


ACTIONS = {'calculate': '年度核算', 'preview': '整本预览', 'generate': '生成正式包', 'export': '导出部署文件'}
IMPORT_NOTICE = '仅导入候选，不自动选入。变化项及关联选择须重新核对；如涉及线上版本，请先在部署主机停供。'


def run_action(workspace, action, *, sources=None, version=None, target=None):
    from scripts.yearbook.edition import coordinate

    if sources is not None:
        sources = load(checked(sources))
        require(isinstance(sources, dict), '补充依据须为 JSON 对象')
    if action == 'export':
        require(version and version.strip() and target, '需要正式版次和新目录')
        target = checked(target)
        require(not target.exists(), '导出目录已存在，请指定新目录')
    return coordinate(workspace, action, sources=sources, version=version, target=target)


def result_text(action, result):
    lines = [result['summary'], '目录：' + result['path']]
    if action == 'calculate':
        lines.extend(['待审文件：' + result['candidates'], '尚未导入。核对差异后再导入，不自动选入。'])
    elif action == 'preview':
        lines.extend(['仅供本机验收。未启动服务，不更改站点或已启用版本。',
                      '另用隔离配置（含独立测试库），yearbook.group_id 与批次一致，yearbook.online: false，',
                      'paths.yearbook: ' + str(Path(result['path']) / 'reader'),
                      '在项目根运行（Bash）：',
                      'BOTERO_CONFIG="隔离配置文件路径" python -m webapp --yearbook-preview --host 127.0.0.1',
                      '登录后打开 /yearbook/2026。核对完毕即关闭验收进程。'])
    elif action == 'generate':
        lines.extend(['正式版次：' + result['version'], '尚未导出或启用。正式版不在本机回放包列表中启用。'])
    else:
        lines.append('仅导出到本机新目录，未上传、未启用。请勿上传工作区、核算结果或本机控制记录。')
    return '\n\n'.join(lines)


def _signature(path):
    with checked(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').digest()


def candidate_diff(workspace, path):
    from scripts.yearbook.edition import compare

    signature = _signature(path)
    groups = compare(workspace, path)
    summary = '  ·  '.join(f'{name} {len(items)} 项' for name, items in groups.items())
    lines = [str(path)] + [name + '\n' + '\n'.join(items) for name, items in groups.items() if items]
    return signature, summary + '\n' + IMPORT_NOTICE, lines


def import_reviewed(workspace, path, signature):
    require(_signature(path) == signature, '待审文件在核对期间已变化，请重新查看差异')
    workspace.import_candidates(path)


def question_kind(row):
    basis = row['payload'].get('basis')
    question = basis.get('question') if isinstance(basis, dict) else None
    return question.get('kind', '') if isinstance(question, dict) else ''


def overview_text(row):
    p = row['payload']
    basis = p.get('basis')
    lines = [row['title'], p.get('text', '')]
    if row['category'] == 'award' and isinstance(basis, dict) and 'sample' in basis:
        lines.append(f"有效样本 {basis['sample']} 人 · 原话依据 {len(p['anchors'])} 条")
    if row['category'] == 'game' and (kind := question_kind(row)):
        q = basis['question']
        types = {'D01': '猜发言者', 'D02': '猜后续', 'D03': '猜月份', 'D04': '猜表情包', 'D05': '个人挑战'}
        choices = [c['text'] or f'图 {i}' for i, c in enumerate(q['choices'], 1)]
        lines = [f"{kind} {types.get(kind, '')} · {q['prompt']}"]
        lines.extend(f'{i}. {choice}' for i, choice in enumerate(choices, 1))
        lines.append(f"答案：{choices[q['correct']]}　揭晓：{q['reveal']}")
        if basis.get('replay'):
            lines.append('可回到相关片段。')
    return '\n'.join(line for line in lines if line)


def question_pictures(workspace, row):
    """仅从该题的已核实来源重建与出题时摘要一致的画面，不解析外部路径。"""
    from scripts.yearbook.quiz_book import picture

    basis = row['payload'].get('basis')
    if not isinstance(basis, dict) or 'question' not in basis:
        return []
    question = basis['question']
    refs = [('题面', question['image'])]
    pictures = {}
    for i, choice in enumerate(question['choices'], 1):
        code, nickname = choice['image'], choice['text']
        if not code:
            continue
        refs.append((f'选项 {i} {nickname}', code))
        if nickname:
            proof = basis.get('proof')
            if not isinstance(proof, list) or not proof:
                raise ValueError('选项缺少身份依据，请重新核算')
            actors = proof[0] if question['variant'] in ('first', 'most') else proof
            require(isinstance(actors, list) and len(actors) == len(question['choices']), '选项身份数量不符')
            uid = actors[i-1]
            require(workspace.identities.get(uid, {}).get('nickname') == nickname, '选项身份已变化，请重新核算')
            raw = picture(public_image(workspace.avatar_bytes(uid))[0])
            require(digest(raw) == code, '选项头像已变化，请重新核算')
            pictures[code] = raw
    refs.append(('揭晓', question['full']))
    for dep in row['deps']:
        if not dep.startswith('image:'):
            continue
        source = workspace.image_bytes(dep)
        require(source, '题图缺失，请重新核算')
        clean = public_image(source)[0]
        for region in (('', 'left', 'right') if question['full'] else ('',)):
            raw = picture(clean, region)
            if raw:
                pictures[digest(raw)] = raw
    require(all(not code or code in pictures for _, code in refs), '题图缺失或已变化，请重新核算')
    return [(label, pictures[code]) for label, code in refs if code]


def selection_review(workspace, rows):
    """只统计本页明确选择的证据；按账号去重，不把同名人合成一个。"""
    catalog = workspace.catalog
    positions, deps, direct = set(), set(), set()
    lines = []
    for row in rows:
        p = row['payload']
        anchors = p.get('anchors', [])
        positions.update(catalog.positions[mid] for mid in anchors)
        if row['category'] == 'image':
            positions.update(catalog.uses.get(row['id'], []))
        basis = p.get('basis')
        if (row['id'].startswith('game:annual-') and isinstance(basis, dict) and basis.get('question')
                and all(key.startswith(('clip:', 'image:')) for key in row['deps'])):
            direct.update(row['deps'])
        else:
            deps.update(row['deps'])
        parts = [p.get('text'), p.get('invalid')]
        if 'answer' in p:
            parts.append(f"答案：{p['answer']}　核实值：{p.get('verified')}")
        if p.get('basis') is not None:
            parts.append('核对依据：' + json.dumps(p['basis'], ensure_ascii=False, indent=2))
        if row['deps']:
            parts.append('依赖：' + '、'.join(row['deps']))
        lines.append('\n'.join(part for part in parts if part))
    # 图片可能被反复使用；一次打开按索引读取，不把聊天全文载入窗口。
    people = set()
    if positions:
        with catalog.path.open('rb') as f:
            for pos in sorted(positions):
                f.seek(catalog.offsets[pos])
                people.add(json.loads(f.readline())['sender'])
    exceptions = []
    seen = set()
    # 先展开普通依赖；同一片段也被整题引用时，不能跳过普通依赖要求的配图。
    while deps or direct:
        expand = bool(deps)
        key = deps.pop() if expand else direct.pop()
        if key in seen:
            continue
        seen.add(key)
        try:
            dep = workspace.detail(key)
        except KeyError:
            exceptions.append(key + ' · 本批缺失')
            continue
        if expand:
            deps.update(dep['deps'])
        state = dep['state']
        if dep['withdrawn'] or state != 'approved':
            label = '已撤下' if dep['withdrawn'] else {'rejected': '已排除', 'changed': '待确认'}.get(state, '未选入')
            exceptions.append(f"{dep['title']} · {key} · {label}")
    scope = f'直接依据 {len(positions)} 条，发送者 {len(people)} 人；依赖 {len(seen)} 项，未获准 {len(exceptions)} 项。'
    if exceptions:
        scope += '未获准的依赖不会随同选入。\n' + '\n'.join(sorted(exceptions))
    return scope, lines
