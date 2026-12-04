"""Render workflows as Mermaid or Graphviz DOT."""

from __future__ import annotations

from skillfusion.compiler.ir import Workflow

_SHAPES = {"input": ("[/", "/]"), "skill": ("[", "]"), "adapter": ("([", "])"), "approval": ("{{", "}}")}


def to_mermaid(wf: Workflow) -> str:
    lines = ["flowchart LR"]
    for n in wf.nodes:
        o, c = _SHAPES.get(n.kind, ("[", "]"))
        mode = "" if n.kind != "skill" else (" · Claude" if n.executor == "claude" else " · deterministic")
        label = (n.label or n.id).replace('"', "'") + mode
        lines.append(f'  {n.id}{o}"{label}"{c}')
    for e in wf.edges:
        style = "-.->" if e.lossy else "-->"
        lines.append(f"  {e.source_node} {style}|{e.type}| {e.target_node}")
    for n in wf.nodes:
        for tok in n.requires_approval:
            for a in wf.nodes:
                if a.kind == "approval" and a.params.get("token") == tok:
                    lines.append(f"  {a.id} ==> {n.id}")
    return "\n".join(lines) + "\n"


def to_dot(wf: Workflow) -> str:
    shapes = {"input": "parallelogram", "skill": "box", "adapter": "ellipse", "approval": "diamond"}
    lines = ["digraph workflow {", "  rankdir=LR;"]
    for n in wf.nodes:
        label = (n.label or n.id).replace('"', "'")
        lines.append(f'  {n.id} [shape={shapes.get(n.kind, "box")}, label="{label}"];')
    for e in wf.edges:
        style = ", style=dashed" if e.lossy else ""
        lines.append(f'  {e.source_node} -> {e.target_node} [label="{e.type}"{style}];')
    for n in wf.nodes:
        for tok in n.requires_approval:
            for a in wf.nodes:
                if a.kind == "approval" and a.params.get("token") == tok:
                    lines.append(f"  {a.id} -> {n.id} [style=bold];")
    lines.append("}")
    return "\n".join(lines) + "\n"
