"""本机候选可引用的补充依据。"""
import re


def has_source(category, evidence):
    return (category == "bot" and isinstance(evidence, dict)
            and evidence.get("source") in ("history", "editor")
            and isinstance(evidence.get("digest"), str)
            and re.fullmatch("[0-9a-f]{64}", evidence["digest"]) is not None)
