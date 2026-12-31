"""核对本批候选与工作台中已保存的内容。"""
from scripts.prepare_yearbook import checked, require
from scripts.yearbook.catalog import fingerprint
from scripts.yearbook.release import load


def compare(workspace, path):
    data = load(checked(path))
    require(data["batch"] == workspace.catalog.signature, "候选批次不符")
    result = {"新增": [], "内容或依据变化": [], "未变化": []}
    seen = set()
    for row in data["items"]:
        clip = row["category"] == "clip"
        key = ("clip:custom-" if clip else row["category"] + ":") + row["id"]
        require(key not in seen, "重复候选")
        seen.add(key)
        current = workspace.index.get(key)
        if not current:
            status = "新增"
        else:
            p = current["payload"]
            if clip:
                same = ([p["start"], p["end"]] == row["anchors"]
                        and p["highlights"] == row.get("highlights", []))
            elif "basis" in row:
                same = fingerprint(row) == p.get("signature")
            else:
                same = (all(row.get(k) == p.get(k) for k in ("text", "title", "metric", "answer", "day"))
                        and row.get("anchors", []) == p.get("anchors") and sorted(row.get("deps", [])) == current["deps"])
            status = "未变化" if same else "内容或依据变化"
        result[status].append(f"{row.get('title', '聊天片段')} · {key}")
    return result
