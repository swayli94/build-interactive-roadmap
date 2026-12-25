#!/usr/bin/env python3
"""Validate and build an interactive roadmap site on an Archify HTML artifact."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date
import hashlib
import html
import json
from pathlib import Path
import re
import sys
from typing import Any, Sequence
from urllib.parse import quote, urlencode


STABLE_CODE = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
STABLE_REFERENCE = re.compile(r"[A-Za-z][A-Za-z0-9_-]*(?:\.[A-Za-z0-9_-]+)+")
SAFE_PAGE = re.compile(r"[a-z0-9][a-z0-9._-]*\.html")


class SiteError(ValueError):
    """A site configuration or Archify compatibility error."""


@dataclass
class SiteModel:
    data: dict[str, Any]
    item_locations: dict[str, str]
    item_codes: dict[str, str]
    code_to_node: dict[str, str]
    node_ids: set[str]


def require_keys(value: dict[str, Any], required: set[str], optional: set[str], where: str) -> None:
    missing = sorted(required - value.keys())
    extra = sorted(value.keys() - required - optional)
    if missing:
        raise SiteError(f"{where}: missing fields: {', '.join(missing)}")
    if extra:
        raise SiteError(f"{where}: unknown fields: {', '.join(extra)}")


def require_dict(value: Any, where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise SiteError(f"{where}: expected an object")
    return value


def require_list(value: Any, where: str) -> list[Any]:
    if not isinstance(value, list):
        raise SiteError(f"{where}: expected an array")
    return value


def require_text(value: Any, where: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        qualifier = "a string" if allow_empty else "a non-empty string"
        raise SiteError(f"{where}: expected {qualifier}")
    return value


def require_string_list(value: Any, where: str, *, unique: bool = True) -> list[str]:
    entries = require_list(value, where)
    result = [require_text(entry, f"{where}[{index}]") for index, entry in enumerate(entries)]
    if unique and len({entry.casefold() for entry in result}) != len(result):
        raise SiteError(f"{where}: duplicate entries are not allowed")
    return result


def validate_page_file(value: Any, where: str) -> str:
    filename = require_text(value, where)
    if not SAFE_PAGE.fullmatch(filename) or filename == "index.html":
        raise SiteError(
            f"{where}: use a lowercase ASCII .html filename without directories; index.html is reserved"
        )
    return filename


def extract_node_ids(base: str) -> set[str]:
    node_ids = {html.unescape(value) for value in re.findall(r'\bdata-node-id="([^"]+)"', base)}
    if not node_ids:
        raise SiteError("base HTML: no Archify data-node-id attributes found")
    return node_ids


def validate_site(data: Any, node_ids: set[str] | None = None) -> SiteModel:
    root = require_dict(data, "site")
    require_keys(
        root,
        {"formatVersion", "title", "version", "updated", "notes", "stages", "roadmapItems", "itemsPage", "pages"},
        set(),
        "site",
    )
    if root["formatVersion"] != 2:
        raise SiteError("site.formatVersion: only version 2 is supported")
    require_text(root["title"], "site.title")
    require_text(root["version"], "site.version")
    updated = require_text(root["updated"], "site.updated")
    try:
        date.fromisoformat(updated)
    except ValueError as exc:
        raise SiteError("site.updated: expected a real date in YYYY-MM-DD form") from exc

    notes = require_dict(root["notes"], "site.notes")
    require_keys(notes, {"title", "items"}, set(), "site.notes")
    require_text(notes["title"], "site.notes.title")
    note_items = require_string_list(notes["items"], "site.notes.items", unique=False)
    if not note_items:
        raise SiteError("site.notes.items: at least one reading note is required")

    stages = require_dict(root["stages"], "site.stages")
    if not stages:
        raise SiteError("site.stages: at least one node detail is required")
    if node_ids is not None:
        unknown_nodes = sorted(set(stages) - node_ids)
        if unknown_nodes:
            raise SiteError(f"site.stages: node IDs absent from base HTML: {', '.join(unknown_nodes)}")

    item_locations: dict[str, str] = {}
    item_codes: dict[str, str] = {}
    code_to_node: dict[str, str] = {}
    for node_id, raw_detail in stages.items():
        where = f"site.stages.{node_id}"
        require_text(node_id, f"{where} key")
        detail = require_dict(raw_detail, where)
        require_keys(detail, {"code", "title", "goal", "items"}, set(), where)
        code = require_text(detail["code"], f"{where}.code")
        if not STABLE_CODE.fullmatch(code):
            raise SiteError(f"{where}.code: use a stable code such as S0 or AUX")
        if code.casefold() in {key.casefold() for key in code_to_node}:
            raise SiteError(f"{where}.code: duplicate roadmap-stage code {code}")
        code_to_node[code] = node_id
        require_text(detail["title"], f"{where}.title")
        require_text(detail["goal"], f"{where}.goal", allow_empty=True)
        items = require_list(detail["items"], f"{where}.items")
        for index, raw_item in enumerate(items):
            item_where = f"{where}.items[{index}]"
            item = require_dict(raw_item, item_where)
            require_keys(item, {"id", "type", "text"}, set(), item_where)
            item_id = require_text(item["id"], f"{item_where}.id")
            if not STABLE_REFERENCE.fullmatch(item_id) or not item_id.startswith(code + "."):
                raise SiteError(f"{item_where}.id: expected {code}.<stable-suffix>, such as {code}.1")
            folded = item_id.casefold()
            if folded in {key.casefold() for key in item_locations}:
                raise SiteError(f"{item_where}.id: duplicate global capability-item ID {item_id}")
            require_text(item["type"], f"{item_where}.type")
            require_text(item["text"], f"{item_where}.text")
            item_locations[item_id] = node_id
            item_codes[item_id] = code

    roadmap_items = require_list(root["roadmapItems"], "site.roadmapItems")
    roadmap_item_ids: set[str] = set()
    optional_text_fields = {"scopeClass", "lifecycle", "stableBaseline", "recordRole", "verificationMode", "acceptanceProfile"}
    for index, raw_item in enumerate(roadmap_items):
        where = f"site.roadmapItems[{index}]"
        item = require_dict(raw_item, where)
        require_keys(
            item,
            {"id", "name", "stage", "purpose", "covers", "dependsOn"},
            {"gate", "gates", "formalChange", "onDemandExternalDependsOn", *optional_text_fields},
            where,
        )
        item_id = require_text(item["id"], f"{where}.id")
        if not STABLE_REFERENCE.fullmatch(item_id):
            raise SiteError(f"{where}.id: use a stable reference such as S0.I1 or S3.I9.a")
        if item_id.casefold() in {key.casefold() for key in roadmap_item_ids}:
            raise SiteError(f"{where}.id: duplicate roadmap-item ID {item_id}")
        roadmap_item_ids.add(item_id)
        require_text(item["name"], f"{where}.name")
        stage = require_text(item["stage"], f"{where}.stage")
        if stage not in code_to_node:
            raise SiteError(f"{where}.stage: unknown roadmap-stage code {stage}")
        require_text(item["purpose"], f"{where}.purpose")
        if "formalChange" in item and item["formalChange"] is not None:
            require_text(item["formalChange"], f"{where}.formalChange")
        for field in optional_text_fields:
            if field in item:
                require_text(item[field], f"{where}.{field}")
        if item.get("recordRole", "executable") not in {"executable", "splitParent"}:
            raise SiteError(f"{where}.recordRole: expected executable or splitParent")
        if item.get("lifecycle", "planned") not in {"planned", "draft", "deferred", "done"}:
            raise SiteError(f"{where}.lifecycle: unknown lifecycle")
        if item.get("stableBaseline", "notRequired") not in {"required", "notRequired", "laterVersion", "aggregate"}:
            raise SiteError(f"{where}.stableBaseline: unknown baseline classification")
        if item.get("acceptanceProfile", "affected") not in {"affected", "all"}:
            raise SiteError(f"{where}.acceptanceProfile: expected affected or all")
        if item.get("recordRole") == "splitParent":
            if item["dependsOn"] or item.get("stableBaseline") != "aggregate" or item.get("formalChange"):
                raise SiteError(f"{where}: splitParent must remain a non-executing aggregate anchor")
        covers = require_string_list(item["covers"], f"{where}.covers")
        unknown_items = sorted(set(covers) - item_locations.keys())
        if unknown_items:
            raise SiteError(f"{where}.covers: unknown capability-item IDs: {', '.join(unknown_items)}")
        require_string_list(item["dependsOn"], f"{where}.dependsOn")
        require_string_list(item.get("onDemandExternalDependsOn", []), f"{where}.onDemandExternalDependsOn")
        if "gate" in item and "gates" in item:
            raise SiteError(f"{where}: use either gate or gates, not both")
        if "gate" in item:
            gates = [require_text(item["gate"], f"{where}.gate")]
        else:
            gates = require_string_list(item.get("gates", []), f"{where}.gates")
        item["gates"] = gates
        item.pop("gate", None)

    for index, raw_item in enumerate(roadmap_items):
        where = f"site.roadmapItems[{index}]"
        for field in ("dependsOn", "onDemandExternalDependsOn"):
            dependencies = raw_item.get(field, [])
            unknown = sorted(set(dependencies) - roadmap_item_ids)
            if unknown:
                raise SiteError(f"{where}.{field}: unknown roadmap-item IDs: {', '.join(unknown)}")
            if raw_item["id"] in dependencies:
                raise SiteError(f"{where}.{field}: self-dependency is not allowed")

    dependency_map = {item["id"]: item["dependsOn"] for item in roadmap_items}
    by_id = {item["id"]: item for item in roadmap_items}
    for item in roadmap_items:
        for dependency in item["dependsOn"]:
            if by_id[dependency].get("recordRole", "executable") == "splitParent":
                raise SiteError(f"site.roadmapItems: executable dependency points to splitParent: {item['id']} -> {dependency}")
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(item_id: str, trail: list[str]) -> None:
        if item_id in visited:
            return
        if item_id in visiting:
            cycle = " -> ".join([*trail, item_id])
            raise SiteError(f"site.roadmapItems: dependency cycle: {cycle}")
        visiting.add(item_id)
        for dependency in dependency_map[item_id]:
            visit(dependency, [*trail, item_id])
        visiting.remove(item_id)
        visited.add(item_id)

    for item_id in dependency_map:
        visit(item_id, [])

    items_page = require_dict(root["itemsPage"], "site.itemsPage")
    page_fields = {"file", "navLabel", "title", "subtitle", "note", "emptyTitle", "emptyText", "footer"}
    require_keys(items_page, page_fields, set(), "site.itemsPage")
    filenames = [validate_page_file(items_page["file"], "site.itemsPage.file")]
    for field in page_fields - {"file"}:
        require_text(items_page[field], f"site.itemsPage.{field}", allow_empty=field == "footer")

    pages = require_list(root["pages"], "site.pages")
    for index, raw_page in enumerate(pages):
        where = f"site.pages[{index}]"
        page = require_dict(raw_page, where)
        page_fields = {"file", "navLabel", "title", "subtitle", "note", "columns", "rows", "footer"}
        require_keys(page, page_fields, set(), where)
        filenames.append(validate_page_file(page["file"], f"{where}.file"))
        for field in page_fields - {"file", "columns", "rows", "footer"}:
            require_text(page[field], f"{where}.{field}")
        require_text(page["footer"], f"{where}.footer", allow_empty=True)
        columns = require_string_list(page["columns"], f"{where}.columns", unique=False)
        if not columns:
            raise SiteError(f"{where}.columns: at least one column is required")
        rows = require_list(page["rows"], f"{where}.rows")
        for row_index, raw_row in enumerate(rows):
            row = require_list(raw_row, f"{where}.rows[{row_index}]")
            if len(row) != len(columns):
                raise SiteError(f"{where}.rows[{row_index}]: expected {len(columns)} cells, found {len(row)}")
            for cell_index, cell in enumerate(row):
                require_text(cell, f"{where}.rows[{row_index}][{cell_index}]", allow_empty=True)

    folded_names = [filename.casefold() for filename in filenames]
    if len(folded_names) != len(set(folded_names)):
        raise SiteError("site pages: duplicate output filenames are not allowed")
    return SiteModel(root, item_locations, item_codes, code_to_node, node_ids or set())


def load_site(path: Path, node_ids: set[str] | None = None) -> SiteModel:
    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)
    return validate_site(data, node_ids)


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise SiteError(f"base HTML: expected one {label}, found {count}")
    return source.replace(old, new, 1)


def replace_pattern_once(source: str, pattern: str, replacement: str, label: str) -> str:
    result, count = re.subn(pattern, lambda _: replacement, source, count=1)
    if count != 1:
        raise SiteError(f"base HTML: expected one {label}, found {count}")
    return result


def replace_cards(source: str, replacement: str) -> str:
    matches = list(re.finditer(r'<div class="cards">', source))
    if len(matches) != 1:
        raise SiteError(f"base HTML: expected one Archify cards container, found {len(matches)}")
    start = matches[0].start()
    depth = 0
    end = None
    for token in re.finditer(r"<div\b[^>]*>|</div>", source[start:], flags=re.IGNORECASE):
        if token.group(0).startswith("</"):
            depth -= 1
            if depth == 0:
                end = start + token.end()
                break
        else:
            depth += 1
    if end is None:
        raise SiteError("base HTML: unclosed Archify cards container")
    return source[:start] + replacement + source[end:]


SITE_STYLE = r'''
<style id="roadmap-site-style" data-generator-revision="2026-12-25-roadmap-item-wide-labels">
.roadmap-site-meta { display: flex; flex: none; align-items: center; gap: 0.85rem; margin-left: auto; color: var(--text-muted); font-size: 0.66rem; white-space: nowrap; }
.roadmap-site-meta span { display: inline-flex; align-items: baseline; gap: 0.28rem; }
.roadmap-site-meta strong, .roadmap-site-meta time { color: var(--text); font-weight: 700; font-variant-numeric: tabular-nums; }
.mapping-links { display: flex; flex-wrap: wrap; align-items: center; gap: 0.45rem 0.8rem; margin-left: auto; }
.mapping-link { color: var(--frontend-stroke); font-size: 0.72rem; text-decoration: none; white-space: nowrap; }
.mapping-link:hover, .mapping-link:focus-visible { text-decoration: underline; }
.focus-chip.has-stage-details:not([hidden]) { display: flex; flex-direction: column; width: min(28rem, calc(100% - 2rem)); min-height: 0; max-width: calc(100% - 2rem); max-height: calc(100% - 2rem); }
.focus-chip.has-stage-details .relationship-lens-head { flex: 0 0 auto; }
.focus-chip.has-stage-details .relationship-lens-eyebrow { text-transform: none; }
.focus-chip.has-stage-details .relationship-lens-list { flex: 0 1 auto; min-height: 0; max-height: min(7rem, 20vh); overflow-y: auto; overscroll-behavior: contain; }
.focus-chip[data-details-expanded="true"] { position: fixed; z-index: 100; margin: 0; transform: none !important; }
.focus-chip[data-details-expanded="true"] .relationship-lens-list { max-height: min(9rem, 22vh); }
.focus-chip[data-details-split="true"] .relationship-lens-list { max-height: none; }
.stage-details { display: flex; flex: 1 1 auto; flex-direction: column; min-height: 0; max-width: none; margin: 0; padding: 0.55rem 0.75rem 0.65rem; overflow: hidden; border-top: 1px solid var(--toolbar-border); color: var(--text); }
.stage-details[hidden] { display: none; }
.stage-details-intro { display: flex; flex: 0 1 auto; flex-direction: column; min-height: 5.4rem; overflow: hidden; }
.stage-details-head { display: flex; flex: none; align-items: baseline; justify-content: space-between; gap: 0.75rem; }
.stage-details-head strong { color: var(--frontend-stroke); font-size: 0.68rem; }
.stage-details-head span { color: var(--text-faint); font-size: 0.52rem; text-align: right; }
.stage-details-goal { flex: 0 1 auto; min-height: 1.55rem; max-height: min(7rem, 20vh); margin: 0.35rem 0 0.45rem; overflow-y: auto; color: var(--text-muted); font-size: 0.62rem; line-height: 1.55; }
.stage-detail-tabs { display: flex; flex: none; align-items: center; gap: 0.3rem; margin: 0 0 0.4rem; }
.stage-detail-tab { padding: 0.22rem 0.42rem; border: 1px solid var(--toolbar-border); border-radius: 0.32rem; background: transparent; color: var(--text-muted); font: inherit; font-size: 0.56rem; cursor: pointer; }
.stage-detail-tab[aria-selected="true"] { border-color: var(--frontend-stroke); background: color-mix(in srgb, var(--frontend-fill) 45%, transparent); color: var(--frontend-stroke); }
.stage-detail-tab span { font-variant-numeric: tabular-nums; }
.stage-change-map-link { margin-left: auto; color: var(--frontend-stroke); font-size: 0.55rem; text-decoration: none; }
.stage-change-map-link:hover, .stage-change-map-link:focus-visible { text-decoration: underline; }
.stage-details-list { display: grid; flex: 1 1 auto; align-content: start; gap: 0.28rem; min-height: 3rem; max-height: min(28vh, 240px); margin: 0; padding: 0 0.3rem 0 0; overflow-y: auto; overscroll-behavior: contain; scrollbar-width: thin; list-style: none; }
.focus-chip[data-details-sized="true"] .stage-details-list, .focus-chip[data-details-expanded="true"] .stage-details-list,
.focus-chip[data-details-sized="true"] .stage-change-list, .focus-chip[data-details-expanded="true"] .stage-change-list { max-height: none; }
.stage-details-list[hidden], .stage-change-list[hidden] { display: none; }
.stage-details-list li { display: grid; grid-template-columns: 3rem 4rem minmax(0, 1fr); gap: 0.35rem; padding: 0.32rem 0.38rem; border: 1px solid transparent; border-radius: 0.35rem; color: var(--text-muted); font-size: 0.6rem; line-height: 1.5; }
.stage-details-list li.is-active { border-color: color-mix(in srgb, var(--frontend-stroke) 55%, var(--toolbar-border)); background: color-mix(in srgb, var(--frontend-fill) 38%, transparent); color: var(--text); }
.stage-item-link { color: var(--frontend-stroke); font-variant-numeric: tabular-nums; font-weight: 800; text-decoration: none; white-space: nowrap; }
.stage-item-link:hover, .stage-item-link:focus-visible { text-decoration: underline; }
.stage-item-type { color: var(--text-faint); font-size: 0.52rem; white-space: nowrap; }
.stage-change-list { flex: 1 1 auto; min-height: 3rem; max-height: min(28vh, 240px); overflow-y: auto; overscroll-behavior: contain; color: var(--text-muted); font-size: 0.6rem; }
.stage-change-empty { padding: 0.75rem; border: 1px dashed var(--toolbar-border); border-radius: 0.4rem; line-height: 1.6; }
.stage-change-empty strong { display: block; margin-bottom: 0.25rem; color: var(--text); }
.stage-change-record { margin-bottom: 0.45rem; padding: 0.5rem; border: 1px solid var(--toolbar-border); border-radius: 0.4rem; }
.stage-change-record.is-active { border-color: var(--frontend-stroke); background: color-mix(in srgb, var(--frontend-fill) 32%, transparent); }
.stage-change-record > a { color: var(--text); font-weight: 800; text-decoration: none; }
.stage-change-record > a:hover, .stage-change-record > a:focus-visible { color: var(--frontend-stroke); text-decoration: underline; }
.stage-change-record dl { display: grid; grid-template-columns: 9rem minmax(0, 1fr); gap: 0.2rem 0.4rem; margin: 0.35rem 0 0; }
.stage-change-record dt { color: var(--text-faint); white-space: nowrap; }
.stage-change-record dd { margin: 0; overflow-wrap: anywhere; }
.relationship-lens-actions #btn-focus-expand { color: var(--frontend-stroke); }
.stage-split-handle { position: relative; display: none; flex: 0 0 1.05rem; min-height: 1.05rem; padding: 0; border-top: 1px solid var(--toolbar-border); border-bottom: 1px solid var(--toolbar-border); background: color-mix(in srgb, var(--toolbar-hover) 58%, transparent); color: var(--text-faint); cursor: row-resize; touch-action: none; user-select: none; }
.focus-chip.has-stage-details .stage-split-handle { display: block; }
.stage-split-handle::after { content: ""; position: absolute; left: 50%; top: 50%; width: 2rem; height: 0.24rem; transform: translate(-50%, -50%); border-top: 1px solid currentColor; border-bottom: 1px solid currentColor; }
.stage-split-handle:hover, .stage-split-handle:focus-visible { background: color-mix(in srgb, var(--frontend-fill) 45%, var(--toolbar-hover)); color: var(--frontend-stroke); }
.stage-split-handle:focus-visible { z-index: 6; outline: 2px solid var(--frontend-stroke); outline-offset: -2px; }
.stage-resize-handle { position: absolute; right: 0; bottom: 0; z-index: 5; display: none; width: 1.35rem; height: 1.35rem; padding: 0; border: 0; background: transparent; cursor: nwse-resize; touch-action: none; }
.focus-chip.has-stage-details .stage-resize-handle { display: block; }
.stage-resize-handle::after { content: ""; position: absolute; right: 0.3rem; bottom: 0.3rem; width: 0.52rem; height: 0.52rem; border-right: 2px solid var(--text-faint); border-bottom: 2px solid var(--text-faint); }
.stage-resize-handle:hover::after { border-color: var(--frontend-stroke); }
.stage-resize-handle:focus-visible { outline: 2px solid var(--frontend-stroke); outline-offset: -2px; }
@media (min-width: 681px) and (max-width: 1700px) {
  .header-row { flex-wrap: wrap; }
  .header-row h1 { flex: none; white-space: nowrap; }
  .roadmap-site-meta { flex: 1 1 100%; margin: 0.1rem 0 0 1.75rem; font-size: 0.62rem; }
  #roadmap-site-notes .card-header { margin-bottom: 0.35rem; }
  #roadmap-site-notes .card ul { margin-block: 0.25rem; }
}
@media (max-width: 680px) {
  .header-row { flex-wrap: wrap; }
  .header-row h1 { white-space: normal; }
  .roadmap-site-meta { width: 100%; margin: 0.25rem 0 0; white-space: normal; }
  .mapping-links { width: 100%; margin: 0.35rem 0 0; }
  .focus-chip.has-stage-details:not([hidden]) { width: calc(100% - 1rem); max-width: calc(100% - 1rem); max-height: calc(100% - 1rem); }
  .stage-details-list, .stage-change-list { max-height: 30vh; }
  .stage-details-list li { grid-template-columns: 2.7rem 3.7rem minmax(0, 1fr); }
}
</style>'''


SITE_SCRIPT = r'''
<script id="roadmap-site-script" data-generator-revision="2026-12-25-roadmap-item-wide-labels">
(function () {
  'use strict';
  var site = __SITE_DATA__;
  var panel = document.getElementById('stage-details');
  var title = document.getElementById('stage-details-title');
  var goal = document.getElementById('stage-details-goal');
  var list = document.getElementById('stage-details-list');
  var changeList = document.getElementById('stage-change-list');
  var itemsTab = document.getElementById('stage-items-tab');
  var changesTab = document.getElementById('stage-changes-tab');
  var changeCount = document.getElementById('stage-change-count');
  var semanticId = document.getElementById('focus-id');
  var focusChip = document.getElementById('focus-chip');
  var expand = document.getElementById('btn-focus-expand');
  var resizeHandle = document.getElementById('stage-resize-handle');
  var splitHandle = document.getElementById('stage-split-handle');
  var relationshipList = document.getElementById('relationship-lens-list');
  if (!panel || !title || !goal || !list || !changeList || !itemsTab || !changesTab || !changeCount || !semanticId || !focusChip || !expand || !resizeHandle || !splitHandle || !relationshipList) return;
  var activeTab = 'items';
  var previousSize = null;
  var splitRatio = null;
  var fitFrame = 0;

  function make(tag, className, text) {
    var element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined && text !== null) element.textContent = String(text);
    return element;
  }

  function clamp(value, minimum, maximum) {
    if (maximum < minimum) return minimum;
    return Math.max(minimum, Math.min(maximum, value));
  }

  function measuredSplitRatio() {
    var upper = panel.getBoundingClientRect().height;
    var lower = relationshipList.getBoundingClientRect().height;
    return upper + lower > 0 ? upper / (upper + lower) : 0.5;
  }

  function updateSplitHandle(ratio) {
    var percent = Math.round(clamp(ratio, 0, 1) * 100);
    splitHandle.setAttribute('aria-valuenow', String(percent));
    splitHandle.setAttribute('aria-valuetext', '能力条目或计划项 ' + percent + '%，入口和出口 ' + (100 - percent) + '%');
  }

  function clearSplit() {
    splitRatio = null;
    panel.style.flex = '';
    relationshipList.style.flex = '';
    delete focusChip.dataset.detailsSplit;
    updateSplitHandle(0.5);
  }

  function applySplit() {
    if (splitRatio === null || focusChip.hidden || panel.hidden) return;
    var total = panel.getBoundingClientRect().height + relationshipList.getBoundingClientRect().height;
    if (total <= 0) return;
    var minimumUpper = Math.min(176, total * 0.65);
    var minimumLower = Math.min(96, total * 0.35);
    var upper = clamp(total * splitRatio, minimumUpper, total - minimumLower);
    focusChip.dataset.detailsSplit = 'true';
    panel.style.flex = '0 0 ' + upper.toFixed(2) + 'px';
    relationshipList.style.flex = '1 1 ' + (total - upper).toFixed(2) + 'px';
    updateSplitHandle(upper / total);
  }

  splitHandle.addEventListener('pointerdown', function (event) {
    if (event.button !== 0) return;
    event.preventDefault();
    event.stopPropagation();
    var total = panel.getBoundingClientRect().height + relationshipList.getBoundingClientRect().height;
    if (total <= 0) return;
    var startY = event.clientY;
    var startRatio = splitRatio === null ? measuredSplitRatio() : splitRatio;
    splitRatio = startRatio;
    applySplit();
    try { splitHandle.setPointerCapture(event.pointerId); } catch (error) {}
    function suppressClick(clickEvent) {
      clickEvent.preventDefault();
      clickEvent.stopPropagation();
    }
    function move(moveEvent) {
      moveEvent.preventDefault();
      moveEvent.stopPropagation();
      splitRatio = startRatio + (moveEvent.clientY - startY) / total;
      applySplit();
    }
    function stop(stopEvent) {
      stopEvent.preventDefault();
      stopEvent.stopPropagation();
      document.removeEventListener('pointermove', move, true);
      document.removeEventListener('pointerup', stop, true);
      document.removeEventListener('pointercancel', stop, true);
      setTimeout(function () { document.removeEventListener('click', suppressClick, true); }, 0);
      fitAfterLayout();
    }
    document.addEventListener('pointermove', move, true);
    document.addEventListener('pointerup', stop, true);
    document.addEventListener('pointercancel', stop, true);
    document.addEventListener('click', suppressClick, true);
  });

  splitHandle.addEventListener('keydown', function (event) {
    if (event.key === 'Home') {
      event.preventDefault();
      event.stopPropagation();
      clearSplit();
      fitAfterLayout();
      return;
    }
    if (event.key !== 'ArrowUp' && event.key !== 'ArrowDown') return;
    event.preventDefault();
    event.stopPropagation();
    var total = panel.getBoundingClientRect().height + relationshipList.getBoundingClientRect().height;
    if (total <= 0) return;
    var step = event.shiftKey ? 64 : 24;
    var direction = event.key === 'ArrowDown' ? 1 : -1;
    splitRatio = (splitRatio === null ? measuredSplitRatio() : splitRatio) + direction * step / total;
    applySplit();
    fitAfterLayout();
  });

  splitHandle.addEventListener('dblclick', function (event) {
    event.preventDefault();
    event.stopPropagation();
    clearSplit();
    fitAfterLayout();
  });

  function hashParams() {
    try { return new URLSearchParams(location.hash.replace(/^#/, '')); }
    catch (error) { return new URLSearchParams(); }
  }

  function currentItem() { return hashParams().get('item') || ''; }
  function currentChange() { return hashParams().get('roadmapItem') || ''; }
  function isExpanded() { return focusChip.dataset.detailsExpanded === 'true'; }

  function revealElement(container, active) {
    if (!active) return;
    var containerRect = container.getBoundingClientRect();
    var activeRect = active.getBoundingClientRect();
    if (activeRect.top < containerRect.top) container.scrollTop -= containerRect.top - activeRect.top;
    else if (activeRect.bottom > containerRect.bottom) container.scrollTop += activeRect.bottom - containerRect.bottom;
  }

  function revealActive() {
    if (activeTab === 'items') revealElement(list, list.querySelector('li.is-active'));
    else revealElement(changeList, changeList.querySelector('.stage-change-record.is-active'));
  }

  function highlight() {
    var item = currentItem();
    var change = currentChange();
    Array.prototype.forEach.call(list.children, function (entry) {
      entry.classList.toggle('is-active', activeTab === 'items' && item === entry.dataset.itemId);
    });
    Array.prototype.forEach.call(changeList.querySelectorAll('.stage-change-record'), function (entry) {
      entry.classList.toggle('is-active', activeTab === 'roadmap-items' && change === entry.dataset.changeId);
    });
    requestAnimationFrame(revealActive);
  }

  function updateExpandButton() {
    var expanded = isExpanded();
    expand.textContent = expanded ? '还原' : '展开';
    expand.setAttribute('aria-pressed', String(expanded));
    expand.setAttribute('aria-label', expanded ? '还原路线阶段详情卡' : '将路线阶段详情卡展开到完整窗口');
    expand.title = expanded ? '还原详情卡（Esc）' : '展开到完整窗口，不受画布高度限制';
  }

  function placementBounds() {
    var padding = window.innerWidth <= 680 ? 8 : 16;
    if (isExpanded()) {
      return {
        left: padding,
        top: padding,
        right: Math.max(padding, window.innerWidth - padding),
        bottom: Math.max(padding, window.innerHeight - padding)
      };
    }
    var parent = focusChip.offsetParent || focusChip.parentElement;
    var parentRect = parent.getBoundingClientRect();
    var left = Math.max(padding, -parentRect.left + padding);
    var top = Math.max(padding, -parentRect.top + padding);
    var right = Math.min(parentRect.width - padding, window.innerWidth - parentRect.left - padding);
    var bottom = Math.min(parentRect.height - padding, window.innerHeight - parentRect.top - padding);
    return {
      left: left,
      top: top,
      right: Math.max(left, right),
      bottom: Math.max(top, bottom)
    };
  }

  function currentPosition() {
    var left = parseFloat(focusChip.style.left);
    var top = parseFloat(focusChip.style.top);
    return {
      left: Number.isFinite(left) ? left : focusChip.offsetLeft,
      top: Number.isFinite(top) ? top : focusChip.offsetTop
    };
  }

  function sizeLimits() {
    var bounds = placementBounds();
    var position = isExpanded() ? bounds : currentPosition();
    return {
      bounds: bounds,
      maxWidth: Math.max(1, bounds.right - Math.max(bounds.left, position.left)),
      maxHeight: Math.max(1, bounds.bottom - Math.max(bounds.top, position.top))
    };
  }

  function applySize(width, height) {
    var limits = sizeLimits();
    var minWidth = Math.min(280, limits.maxWidth);
    var minHeight = Math.min(240, limits.maxHeight);
    focusChip.style.width = clamp(width, minWidth, limits.maxWidth) + 'px';
    focusChip.style.height = clamp(height, minHeight, limits.maxHeight) + 'px';
    focusChip.dataset.detailsSized = 'true';
    applySplit();
  }

  function constrainPosition() {
    var bounds = placementBounds();
    var rect = focusChip.getBoundingClientRect();
    if (isExpanded()) {
      focusChip.style.left = bounds.left + 'px';
      focusChip.style.top = bounds.top + 'px';
      return;
    }
    var position = currentPosition();
    var maximumLeft = Math.max(bounds.left, bounds.right - rect.width);
    var maximumTop = Math.max(bounds.top, bounds.bottom - rect.height);
    focusChip.style.left = Math.round(clamp(position.left, bounds.left, maximumLeft)) + 'px';
    focusChip.style.top = Math.round(clamp(position.top, bounds.top, maximumTop)) + 'px';
  }

  function setExpanded(expanded) {
    if (expanded === isExpanded()) {
      fitAfterLayout();
      return;
    }
    if (expanded) {
      previousSize = {
        width: focusChip.style.width,
        height: focusChip.style.height,
        left: focusChip.style.left,
        top: focusChip.style.top,
        maxWidth: focusChip.style.maxWidth,
        maxHeight: focusChip.style.maxHeight,
        sized: focusChip.dataset.detailsSized === 'true'
      };
      focusChip.dataset.detailsExpanded = 'true';
      var bounds = placementBounds();
      applySize(bounds.right - bounds.left, bounds.bottom - bounds.top);
      constrainPosition();
    } else {
      focusChip.dataset.detailsExpanded = 'false';
      if (previousSize) {
        focusChip.style.width = previousSize.width;
        focusChip.style.height = previousSize.height;
        focusChip.style.left = previousSize.left;
        focusChip.style.top = previousSize.top;
        focusChip.style.maxWidth = previousSize.maxWidth;
        focusChip.style.maxHeight = previousSize.maxHeight;
        if (previousSize.sized) focusChip.dataset.detailsSized = 'true';
        else delete focusChip.dataset.detailsSized;
      }
      previousSize = null;
    }
    updateExpandButton();
    fitAfterLayout();
  }

  function leaveExpanded() {
    if (isExpanded()) setExpanded(false);
  }

  expand.addEventListener('click', function () { setExpanded(!isExpanded()); });
  /* Archify treats an ordinary outside click as a request to clear focus. Zoom
     controls are part of the diagram reading flow, so handle them before that
     outside-click listener and preserve the current roadmap-stage card. */
  window.addEventListener('click', function (event) {
    var target = event.target && typeof event.target.closest === 'function'
      ? event.target.closest('.diagram-nav [data-view="in"], .diagram-nav [data-view="out"], .diagram-nav [data-view="reset"]')
      : null;
    if (!target || target.disabled || !window.Archify || !Archify.view) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    var action = target.getAttribute('data-view');
    if (action === 'in') Archify.view.zoomIn();
    else if (action === 'out') Archify.view.zoomOut();
    else Archify.view.reset();
    fitAfterLayout();
  }, true);
  document.addEventListener('keydown', function (event) {
    if (event.key !== 'Escape' || !isExpanded()) return;
    event.preventDefault();
    event.stopPropagation();
    setExpanded(false);
  }, true);

  resizeHandle.addEventListener('pointerdown', function (event) {
    if (event.button !== 0) return;
    event.preventDefault();
    event.stopPropagation();
    leaveExpanded();
    var rect = focusChip.getBoundingClientRect();
    applySize(rect.width, rect.height);
    var startX = event.clientX;
    var startY = event.clientY;
    var startWidth = focusChip.getBoundingClientRect().width;
    var startHeight = focusChip.getBoundingClientRect().height;
    try { resizeHandle.setPointerCapture(event.pointerId); } catch (error) {}
    function suppressClick(clickEvent) {
      clickEvent.preventDefault();
      clickEvent.stopPropagation();
    }
    function move(moveEvent) {
      moveEvent.preventDefault();
      moveEvent.stopPropagation();
      applySize(startWidth + moveEvent.clientX - startX, startHeight + moveEvent.clientY - startY);
      constrainPosition();
    }
    function stop(stopEvent) {
      stopEvent.preventDefault();
      stopEvent.stopPropagation();
      document.removeEventListener('pointermove', move, true);
      document.removeEventListener('pointerup', stop, true);
      document.removeEventListener('pointercancel', stop, true);
      setTimeout(function () { document.removeEventListener('click', suppressClick, true); }, 0);
    }
    document.addEventListener('pointermove', move, true);
    document.addEventListener('pointerup', stop, true);
    document.addEventListener('pointercancel', stop, true);
    document.addEventListener('click', suppressClick, true);
  });

  resizeHandle.addEventListener('keydown', function (event) {
    var keys = ['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'];
    if (keys.indexOf(event.key) < 0) return;
    event.preventDefault();
    leaveExpanded();
    var rect = focusChip.getBoundingClientRect();
    var step = event.shiftKey ? 96 : 32;
    var dx = event.key === 'ArrowRight' ? step : event.key === 'ArrowLeft' ? -step : 0;
    var dy = event.key === 'ArrowDown' ? step : event.key === 'ArrowUp' ? -step : 0;
    applySize(rect.width + dx, rect.height + dy);
    constrainPosition();
  });

  function fitCard() {
    fitFrame = 0;
    if (focusChip.hidden || !focusChip.classList.contains('has-stage-details')) return;
    var bounds = placementBounds();
    focusChip.style.maxWidth = Math.max(1, bounds.right - bounds.left) + 'px';
    focusChip.style.maxHeight = Math.max(1, bounds.bottom - bounds.top) + 'px';
    if (isExpanded()) applySize(bounds.right - bounds.left, bounds.bottom - bounds.top);
    constrainPosition();
    if (!isExpanded() && focusChip.dataset.detailsSized === 'true') {
      var rect = focusChip.getBoundingClientRect();
      applySize(rect.width, rect.height);
      constrainPosition();
    }
    applySplit();
    requestAnimationFrame(revealActive);
  }

  function fitAfterLayout() {
    fitCard();
    if (fitFrame) cancelAnimationFrame(fitFrame);
    fitFrame = requestAnimationFrame(fitCard);
    if (window.Archify && Archify.viewerChromeLayout && typeof Archify.viewerChromeLayout.whenStable === 'function') {
      Archify.viewerChromeLayout.whenStable().then(fitCard);
    }
  }

  window.addEventListener('resize', fitAfterLayout);
  if (typeof ResizeObserver === 'function' && focusChip.parentElement) {
    new ResizeObserver(fitAfterLayout).observe(focusChip.parentElement);
  }

  function syncTabs() {
    var showingItems = activeTab === 'items';
    itemsTab.setAttribute('aria-selected', String(showingItems));
    changesTab.setAttribute('aria-selected', String(!showingItems));
    itemsTab.tabIndex = showingItems ? 0 : -1;
    changesTab.tabIndex = showingItems ? -1 : 0;
    list.hidden = !showingItems;
    changeList.hidden = showingItems;
  }

  function selectTab(tab, updateHash) {
    activeTab = tab === 'roadmap-items' ? 'roadmap-items' : 'items';
    if (updateHash) {
      var params = hashParams();
      params.set('tab', activeTab);
      if (activeTab === 'roadmap-items') params.delete('item');
      else params.delete('roadmapItem');
      history.replaceState(null, '', '#' + params.toString());
    }
    syncTabs();
    highlight();
    fitAfterLayout();
  }

  function addDefinition(definitions, term, value) {
    definitions.appendChild(make('dt', '', term));
    definitions.appendChild(make('dd', '', value));
  }

  function renderChanges(detail) {
    var changes = detail.roadmapItems || [];
    changeCount.textContent = String(changes.length);
    changeList.replaceChildren();
    if (!changes.length) {
      var empty = make('div', 'stage-change-empty');
      empty.appendChild(make('strong', '', site.emptyItemTitle));
      empty.appendChild(document.createTextNode(site.emptyItemText + ' '));
      var emptyLink = make('a', 'stage-change-map-link', '查看关联规则与总表 →');
      emptyLink.href = site.itemsFile;
      empty.appendChild(emptyLink);
      changeList.appendChild(empty);
      return;
    }
    changes.forEach(function (change) {
      var record = make('article', 'stage-change-record');
      record.dataset.changeId = change.id;
      var link = make('a', '', change.id + ' · ' + change.name);
      link.href = site.itemsFile + '#item-' + encodeURIComponent(change.id);
      record.appendChild(link);
      var definitions = make('dl');
      var gates = change.gates || (change.gate ? [change.gate] : []);
      var lifecycle = change.lifecycle || 'planned';
      var scopeClass = change.scopeClass || 'mainline';
      addDefinition(definitions, '范围／生命周期', scopeClass + '／' + lifecycle);
      addDefinition(definitions, '记录角色／稳定基线', (change.recordRole || 'executable') + '／' + (change.stableBaseline || 'notRequired'));
      addDefinition(definitions, '目的与范围', change.purpose);
      addDefinition(definitions, '覆盖能力条目', (change.covers || []).join('、') || '未登记');
      addDefinition(definitions, '前置计划项', (change.dependsOn || []).join('、') || '无');
      addDefinition(definitions, '按需外部前置', (change.onDemandExternalDependsOn || []).join('、') || '无');
      addDefinition(definitions, '首验门', gates.join('、') || '未登记');
      addDefinition(definitions, 'acceptanceProfile', change.acceptanceProfile || 'affected');
      addDefinition(definitions, '正式 OpenSpec Change', change.formalChange || '尚未登记');
      record.appendChild(definitions);
      changeList.appendChild(record);
    });
  }

  function render() {
    var id = semanticId.textContent.trim();
    var detail = site.stages[id];
    focusChip.classList.toggle('has-stage-details', Boolean(detail));
    expand.hidden = !detail;
    if (!detail) {
      if (isExpanded()) setExpanded(false);
      focusChip.style.maxWidth = '';
      focusChip.style.maxHeight = '';
      focusChip.style.width = '';
      focusChip.style.height = '';
      focusChip.style.left = '';
      delete focusChip.dataset.detailsSized;
      clearSplit();
      panel.hidden = true;
      list.replaceChildren();
      changeList.replaceChildren();
      return;
    }
    title.textContent = detail.code + ' · ' + detail.title;
    goal.textContent = detail.goal;
    goal.hidden = !detail.goal;
    list.replaceChildren();
    detail.items.forEach(function (item) {
      var entry = make('li');
      entry.id = id + '-item-' + item.id;
      entry.dataset.itemId = item.id;
      var link = make('a', 'stage-item-link', item.id);
      link.href = '#focus=' + encodeURIComponent(id) + '&tab=items&item=' + encodeURIComponent(item.id);
      link.setAttribute('aria-label', '定位 ' + item.id);
      entry.appendChild(link);
      entry.appendChild(make('span', 'stage-item-type', item.type));
      entry.appendChild(make('span', '', item.text));
      list.appendChild(entry);
    });
    renderChanges(detail);
    panel.hidden = false;
    syncTabs();
    fitAfterLayout();
    highlight();
  }

  itemsTab.addEventListener('click', function () { selectTab('items', true); });
  changesTab.addEventListener('click', function () { selectTab('roadmap-items', true); });
  [itemsTab, changesTab].forEach(function (tab) {
    tab.addEventListener('keydown', function (event) {
      if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
      event.preventDefault();
      var target = activeTab === 'items' ? changesTab : itemsTab;
      selectTab(target === itemsTab ? 'items' : 'roadmap-items', true);
      target.focus();
    });
  });
  new MutationObserver(render).observe(semanticId, { childList: true, characterData: true, subtree: true });
  window.addEventListener('hashchange', function () {
    selectTab(hashParams().get('tab') === 'roadmap-items' ? 'roadmap-items' : 'items', false);
    if (currentChange()) setExpanded(true);
  });
  selectTab(hashParams().get('tab') === 'roadmap-items' ? 'roadmap-items' : 'items', false);
  updateExpandButton();
  render();
  if (currentChange()) setExpanded(true);
})();
</script>'''


DETAIL_SECTION = '''
            <section class="stage-details" id="stage-details" hidden aria-label="Roadmap Stage 的能力条目与计划项">
              <div class="stage-details-intro" id="stage-details-intro">
                <div class="stage-details-head"><strong id="stage-details-title"></strong><span>稳定编号 · 可展开查看</span></div>
                <p class="stage-details-goal" id="stage-details-goal"></p>
                <div class="stage-detail-tabs" role="tablist" aria-label="路线阶段记录类型">
                  <button id="stage-items-tab" class="stage-detail-tab" type="button" role="tab" aria-selected="true" aria-controls="stage-details-list">能力条目</button>
                  <button id="stage-changes-tab" class="stage-detail-tab" type="button" role="tab" aria-selected="false" aria-controls="stage-change-list" tabindex="-1">计划项 <span id="stage-change-count">0</span></button>
                  <a class="stage-change-map-link" href="__CHANGES_FILE__">关联表</a>
                </div>
              </div>
              <ol class="stage-details-list" id="stage-details-list" role="tabpanel" aria-labelledby="stage-items-tab"></ol>
              <div class="stage-change-list" id="stage-change-list" role="tabpanel" aria-labelledby="stage-changes-tab" hidden></div>
            </section>'''


SPLIT_HANDLE = '<div class="stage-split-handle" id="stage-split-handle" role="separator" tabindex="0" aria-orientation="horizontal" aria-label="调整 Roadmap Stage 详情与入口出口关系的高度" aria-valuemin="0" aria-valuemax="100" aria-valuenow="50" title="拖动调整详情与关系；方向键微调；双击或 Home 恢复自动布局"></div>'


def stage_payload(model: SiteModel) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    for node_id, source_detail in model.data["stages"].items():
        associated: list[dict[str, Any]] = []
        for change in model.data["roadmapItems"]:
            related_nodes = {model.code_to_node[change["stage"]]}
            related_nodes.update(model.item_locations[item] for item in change["covers"])
            if node_id in related_nodes:
                associated.append(change)
        payload[node_id] = {
            "code": source_detail["code"],
            "title": source_detail["title"],
            "goal": source_detail["goal"],
            "items": source_detail["items"],
            "roadmapItems": associated,
        }
    return payload


def safe_json(value: Any) -> str:
    return (
        json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        .replace("</", "<\\/")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def build_index(base: str, model: SiteModel) -> str:
    if 'id="stage-details"' in base or 'id="roadmap-site-script"' in base:
        raise SiteError("base HTML: roadmap site enhancements are already present; use the original Archify HTML")
    site = model.data
    title = html.escape(site["title"])
    version = html.escape(site["version"])
    updated = html.escape(site["updated"])
    base = replace_pattern_once(
        base,
        r"<title>.*?</title>",
        f"<title>{title}</title>",
        "document title",
    )
    metadata = (
        f"<h1>{title}</h1>\n"
        f'        <div class="roadmap-site-meta" id="roadmap-site-meta" aria-label="路线版本信息">'
        f"<span>版本 <strong>{version}</strong></span>"
        f'<span>最终修改日期 <time datetime="{updated}">{updated}</time></span></div>'
    )
    base = replace_pattern_once(base, r"<h1>.*?</h1>", metadata, "Archify page heading")

    links = [site["itemsPage"], *site["pages"]]
    navigation = "\n".join(
        f'            <a class="mapping-link" href="{quote(page["file"])}">{html.escape(page["navLabel"])}</a>'
        for page in links
    )
    note_items = "\n".join(
        f"          <li>&bull; {html.escape(item)}</li>" for item in site["notes"]["items"]
    )
    cards = f'''<div class="cards" id="roadmap-site-notes">
      <div class="card">
        <div class="card-header">
          <div class="card-dot cyan"></div>
          <h3>{html.escape(site["notes"]["title"])}</h3>
          <nav class="mapping-links" aria-label="路线关联页面">
{navigation}
          </nav>
        </div>
        <ul>
{note_items}
        </ul>
      </div>
    </div>'''
    base = replace_cards(base, cards)

    original_close_button = '<button id="btn-focus-clear" type="button" aria-label="关闭语义护照" title="关闭">&#215;</button>'
    close_button = '<button id="btn-focus-clear" type="button" aria-label="关闭 Roadmap Stage 详情" title="关闭">&#215;</button>'
    expand_button = '<button id="btn-focus-expand" type="button" aria-label="展开路线阶段详情卡" aria-pressed="false" title="展开详情卡" hidden>展开</button>'
    base = replace_once(base, original_close_button, expand_button + "\n            " + close_button, "focus close button")
    base = replace_once(
        base,
        '<span class="relationship-lens-eyebrow">语义护照</span>',
        '<span class="relationship-lens-eyebrow">Roadmap Stage 详情</span>',
        "focus detail heading",
    )
    base = replace_once(
        base,
        '"viewer.passport.eyebrow":"语义护照"',
        '"viewer.passport.eyebrow":"Roadmap Stage 详情"',
        "focus detail heading translation",
    )
    base = replace_once(
        base,
        '"viewer.passport.close":"关闭语义护照"',
        '"viewer.passport.close":"关闭 Roadmap Stage 详情"',
        "focus close translation",
    )
    relationship_list = '<div class="relationship-lens-list" id="relationship-lens-list" aria-label="关联关系"></div>'
    changes_file = quote(site["itemsPage"]["file"])
    detail_section = DETAIL_SECTION.replace("__CHANGES_FILE__", changes_file)
    resize_handle = '<span class="stage-resize-handle" id="stage-resize-handle" role="separator" tabindex="0" aria-label="调整详情卡大小；也可使用方向键" title="拖动调整大小"></span>'
    base = replace_once(
        base,
        relationship_list,
        detail_section + "\n        " + SPLIT_HANDLE + "\n        " + relationship_list + "\n        " + resize_handle,
        "relationship list anchor",
    )
    base = replace_once(base, "</head>", SITE_STYLE + "\n</head>", "head closing tag")

    script_data = {
        "stages": stage_payload(model),
        "itemsFile": changes_file,
        "emptyItemTitle": site["itemsPage"]["emptyTitle"],
        "emptyItemText": site["itemsPage"]["emptyText"],
    }
    script = SITE_SCRIPT.replace("__SITE_DATA__", safe_json(script_data))
    base = replace_once(base, "</body>", script + "\n</body>", "body closing tag")
    return base


PAGE_STYLE = r'''
    :root { color-scheme: light; --bg: #f4f7f8; --panel: #fff; --text: #183238; --muted: #526b70; --line: #d8e3e5; --accent: #087f8c; --head: #eaf4f4; }
    @media (prefers-color-scheme: dark) {
      :root { color-scheme: dark; --bg: #10191c; --panel: #172428; --text: #e6f0f1; --muted: #b1c3c6; --line: #32474c; --accent: #69d2d8; --head: #20363a; }
    }
    * { box-sizing: border-box; }
    body { margin: 0; padding: 2rem; background: var(--bg); color: var(--text); font-family: "Microsoft YaHei", "PingFang SC", system-ui, sans-serif; line-height: 1.6; }
    main { max-width: 1500px; margin: 0 auto; }
    a { color: var(--accent); text-decoration: none; }
    a:hover, a:focus-visible { text-decoration: underline; }
    a:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
    header { margin-bottom: 1.25rem; }
    h1 { margin: 0.4rem 0 0.5rem; font-size: clamp(1.35rem, 2.5vw, 2rem); line-height: 1.3; }
    .subtitle, .note { color: var(--muted); }
    .subtitle { margin: 0; }
    .page-meta { display: flex; flex-wrap: wrap; gap: 0.4rem 1rem; margin-top: 0.55rem; color: var(--muted); font-size: 0.8rem; }
    .page-meta strong, .page-meta time { color: var(--text); font-variant-numeric: tabular-nums; }
    .page-nav { display: flex; flex-wrap: wrap; gap: 0.45rem 1rem; margin-top: 0.65rem; font-size: 0.88rem; }
    .page-nav [aria-current="page"] { color: var(--text); font-weight: 700; }
    section { padding: 1.25rem; background: var(--panel); border: 1px solid var(--line); border-radius: 0.75rem; }
    .note { margin: 0 0 1rem; font-size: 0.88rem; }
    .table-wrap { overflow-x: auto; }
    table { width: 100%; border-collapse: collapse; font-size: 0.82rem; }
    th, td { padding: 0.7rem 0.75rem; border-bottom: 1px solid var(--line); text-align: left; vertical-align: top; }
    th { background: var(--head); color: var(--text); font-weight: 700; }
    td { color: var(--muted); overflow-wrap: anywhere; }
    td:first-child { color: var(--text); font-weight: 700; }
    tbody tr:last-child td { border-bottom: 0; }
    tbody tr:target { background: color-mix(in srgb, var(--accent) 12%, transparent); }
    .cell-list { display: grid; gap: 0.2rem; margin: 0; padding: 0; list-style: none; }
    .secondary { color: var(--muted); font-size: 0.92em; font-weight: 400; }
    .empty-row td { padding: 2.5rem 1rem; text-align: center; color: var(--muted); }
    .empty-row strong { display: block; margin-bottom: 0.35rem; color: var(--text); }
    footer { margin-top: 1rem; color: var(--muted); font-size: 0.8rem; }
    @media (max-width: 700px) { body { padding: 1rem; } section { padding: 0.8rem; } }
    @media print {
      body { padding: 0; background: #fff; color: #000; }
      section { border: 0; padding: 0; }
      .table-wrap { overflow: visible; }
      table { min-width: 0 !important; font-size: 9pt; }
      a { color: #000; }
      .page-nav { display: none; }
    }
'''


def index_href(node_id: str, tab: str, *, item: str | None = None, change: str | None = None) -> str:
    params = [("focus", node_id), ("tab", tab)]
    if item:
        params.append(("item", item))
    if change:
        params.append(("roadmapItem", change))
    return "index.html#" + urlencode(params)


def page_navigation(site: dict[str, Any], current_file: str) -> str:
    links = []
    for page in [site["itemsPage"], *site["pages"]]:
        current = ' aria-current="page"' if page["file"] == current_file else ""
        links.append(
            f'<a href="{quote(page["file"])}"{current}>{html.escape(page["navLabel"])}</a>'
        )
    return "\n      ".join(links)


def render_table_page(
    site: dict[str, Any],
    page: dict[str, Any],
    columns: Sequence[str],
    rows_html: Sequence[Sequence[str]],
    *,
    empty_title: str = "暂无记录",
    empty_text: str = "当前配置没有表格行。",
    row_ids: Sequence[str | None] | None = None,
) -> str:
    headings = "".join(f"<th scope=\"col\">{html.escape(column)}</th>" for column in columns)
    body_rows: list[str] = []
    for index, row in enumerate(rows_html):
        row_id = row_ids[index] if row_ids else None
        id_attribute = f' id="item-{html.escape(row_id)}"' if row_id else ""
        cells = "".join(f"<td>{cell}</td>" for cell in row)
        body_rows.append(f"          <tr{id_attribute}>{cells}</tr>")
    if not body_rows:
        body_rows.append(
            f'          <tr class="empty-row"><td colspan="{len(columns)}">'
            f"<strong>{html.escape(empty_title)}</strong>{html.escape(empty_text)}</td></tr>"
        )
    min_width = max(720, 150 * len(columns))
    return f'''<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(page["title"])}</title>
  <style>{PAGE_STYLE}  </style>
</head>
<body>
<main>
  <header>
    <a href="index.html">← 返回 {html.escape(site["title"])}</a>
    <h1>{html.escape(page["title"])}</h1>
    <p class="subtitle">{html.escape(page["subtitle"])}</p>
    <div class="page-meta"><span>版本 <strong>{html.escape(site["version"])}</strong></span><span>最终修改日期 <time datetime="{html.escape(site["updated"])}">{html.escape(site["updated"])}</time></span></div>
    <nav class="page-nav" aria-label="路线关联页面">
      {page_navigation(site, page["file"])}
    </nav>
  </header>
  <section>
    <p class="note">{html.escape(page["note"])}</p>
    <div class="table-wrap">
      <table style="min-width: {min_width}px">
        <thead><tr>{headings}</tr></thead>
        <tbody>
{chr(10).join(body_rows)}
        </tbody>
      </table>
    </div>
  </section>
  <footer>{html.escape(page["footer"])}</footer>
</main>
</body>
</html>
'''


def render_roadmap_items_page(model: SiteModel) -> str:
    site = model.data
    page = site["itemsPage"]
    columns = ["计划项／来源锚点", "名称", "主路线阶段", "目的与范围", "覆盖能力条目", "前置计划项", "首验门", "范围／生命周期", "稳定基线", "正式 OpenSpec Change"]
    rows: list[list[str]] = []
    row_ids: list[str] = []
    for change in site["roadmapItems"]:
        change_id = change["id"]
        primary_node = model.code_to_node[change["stage"]]
        change_link = (
            f'<a href="{html.escape(index_href(primary_node, "roadmap-items", change=change_id))}">'
            f"{html.escape(change_id)}</a>"
        )
        stage_link = (
            f'<a href="{html.escape(index_href(primary_node, "items"))}">'
            f"{html.escape(change['stage'])}</a>"
        )
        cover_items = []
        for item_id in change["covers"]:
            node_id = model.item_locations[item_id]
            cover_items.append(
                f'<li><a href="{html.escape(index_href(node_id, "items", item=item_id))}">'
                f"{html.escape(item_id)}</a></li>"
            )
        covers = '<ul class="cell-list">' + "".join(cover_items) + "</ul>" if cover_items else "—"
        dependencies = "、".join(
            f'<a href="#item-{quote(dependency)}">{html.escape(dependency)}</a>'
            for dependency in change["dependsOn"]
        ) or "无"
        route_state = f"{change.get('scopeClass', 'mainline')}／{change.get('lifecycle', 'planned')}"
        formal_change = change.get("formalChange") or "—"
        rows.append([
            change_link,
            html.escape(change["name"]),
            stage_link,
            html.escape(change["purpose"]),
            covers,
            dependencies,
            html.escape("、".join(change["gates"]) or "未登记"),
            html.escape(route_state),
            html.escape(change.get("stableBaseline", "notRequired")),
            html.escape(formal_change),
        ])
        row_ids.append(change_id)
    return render_table_page(
        site, page, columns, rows,
        empty_title=page["emptyTitle"], empty_text=page["emptyText"], row_ids=row_ids,
    )


def file_record(path: Path, output_dir: Path) -> dict[str, Any]:
    payload = path.read_bytes()
    return {
        "file": path.relative_to(output_dir).as_posix(),
        "bytes": len(payload),
        "sha256": hashlib.sha256(payload).hexdigest(),
    }


def build_site(base_path: Path, site_path: Path, output_dir: Path) -> dict[str, Any]:
    base = base_path.read_text(encoding="utf-8")
    model = load_site(site_path, extract_node_ids(base))
    pages = {"index.html": build_index(base, model)}
    changes_file = model.data["itemsPage"]["file"]
    pages[changes_file] = render_roadmap_items_page(model)
    for page in model.data["pages"]:
        columns = page["columns"]
        rows = [[html.escape(cell) for cell in row] for row in page["rows"]]
        pages[page["file"]] = render_table_page(model.data, page, columns, rows)

    output_dir.mkdir(parents=True, exist_ok=True)
    for filename, content in pages.items():
        (output_dir / filename).write_text(content, encoding="utf-8", newline="\n")
    records = [file_record(output_dir / filename, output_dir) for filename in sorted(pages)]
    return {
        "ok": True,
        "base": str(base_path),
        "site": str(site_path),
        "outputDir": str(output_dir),
        "stages": len(model.data["stages"]),
        "capabilityItems": len(model.item_locations),
        "roadmapItems": len(model.data["roadmapItems"]),
        "fileCount": len(records),
        "files": records,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build a multi-page interactive roadmap on an Archify workflow HTML artifact."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    validate = subparsers.add_parser("validate", help="Validate site JSON and optional base HTML")
    validate.add_argument("site", type=Path)
    validate.add_argument("base", nargs="?", type=Path)
    build = subparsers.add_parser("build", help="Build index and association/table HTML files")
    build.add_argument("base", type=Path)
    build.add_argument("site", type=Path)
    build.add_argument("output_dir", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        if args.command == "validate":
            site_path = args.site.expanduser().resolve()
            node_ids = None
            base_path = None
            if args.base:
                base_path = args.base.expanduser().resolve()
                node_ids = extract_node_ids(base_path.read_text(encoding="utf-8"))
            model = load_site(site_path, node_ids)
            result = {
                "ok": True,
                "site": str(site_path),
                "base": str(base_path) if base_path else None,
                "stages": len(model.data["stages"]),
                "capabilityItems": len(model.item_locations),
                "roadmapItems": len(model.data["roadmapItems"]),
                "extraPages": len(model.data["pages"]),
            }
        else:
            result = build_site(
                args.base.expanduser().resolve(),
                args.site.expanduser().resolve(),
                args.output_dir.expanduser().resolve(),
            )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
