# -*- coding: utf-8 -*-
"""AI 汇总：调用 OpenAI 兼容接口为项目生成完成度与一句话介绍。

逻辑对齐 desk-shelf 原版（main.js aiSummarize）：
- 把项目结构信息发给模型，要求返回 JSON 完成度 + 中文一句话介绍；
- 任何失败（未配置 Key / 网络 / 解析）都抛异常，由调用方回退到本地启发式；
- 仅依赖标准库 urllib，不新增第三方包；离线/未启用时完全不联网。
"""

import json
import re
import urllib.request

DEFAULT_ENDPOINT = "https://api.openai.com/v1/chat/completions"
DEFAULT_MODEL = "gpt-4o-mini"
TIMEOUT_SECONDS = 20

_SYSTEM_PROMPT = (
    "你是项目梳理助手。下面是一批本地项目文件夹的结构信息。"
    "请为每个项目：1) 估算完成度 completion（0-100 的整数，依据是否有说明、源码、"
    "版本管理、测试、构建配置、资源等）；2) 写一句简短中文介绍 intro"
    "（白描、只陈述事实、不评价、不鼓励、不引导）。"
    '返回 JSON：{"items":[{"name":项目名,"completion":数字,"intro":"介绍"}]}，按输入顺序对应。'
)


def _build_payload(projects):
    return [
        {
            "name": p.get("name", "?"),
            "fileCount": p.get("fileCount", 0),
            "topTypes": p.get("topTypes", []),
            "flags": p.get("flags", {}),
            "sampleFiles": p.get("sampleFiles", [])[:20],
        }
        for p in projects
    ]


def summarize(projects, cfg):
    """调用 AI 接口，返回 {项目名: {"completion": int, "intro": str}}。

    cfg 需要的字段：aiKey（必填）、aiEndpoint、aiModel、aiJsonMode。
    任何失败都会抛出异常，调用方负责捕获并回退启发式。
    """
    key = (cfg.get("aiKey") or "").strip()
    if not key:
        raise ValueError("未配置 API Key")
    endpoint = (cfg.get("aiEndpoint") or DEFAULT_ENDPOINT).strip()
    model = cfg.get("aiModel") or DEFAULT_MODEL

    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(_build_payload(projects), ensure_ascii=False)},
        ],
        "temperature": 0.3,
    }
    if cfg.get("aiJsonMode") is not False:
        body["response_format"] = {"type": "json_object"}

    request = urllib.request.Request(
        endpoint,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + key,
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        data = json.loads(response.read().decode("utf-8"))

    content = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    parsed = _parse_json(content)
    items = parsed.get("items") or parsed.get("projects") or []

    result = {}
    for item in items:
        name = item.get("name")
        if not name:
            continue
        entry = {}
        if isinstance(item.get("completion"), (int, float)):
            entry["completion"] = max(0, min(100, int(round(item["completion"]))))
        if isinstance(item.get("intro"), str) and item["intro"].strip():
            entry["intro"] = item["intro"].strip()
        result[name] = entry
    return result


def _parse_json(content):
    try:
        return json.loads(content)
    except (ValueError, TypeError):
        match = re.search(r"\{[\s\S]*\}", content or "")
        if match:
            return json.loads(match.group(0))
        raise ValueError("AI 返回无法解析")


def apply_to_projects(projects, summary):
    """把 AI 结果合并进项目列表；只覆盖有返回的项，其余保持启发式值。"""
    for project in projects:
        entry = summary.get(project.get("name"))
        if not entry:
            continue
        if "completion" in entry:
            project["aiCompletion"] = entry["completion"]
        if "intro" in entry:
            project["aiIntro"] = entry["intro"]
