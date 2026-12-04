"""The compilation pipeline.

    natural-language task
      -> capability matching (intent + scores)
      -> skill selection (planner)
      -> contract resolution (ports, types, adapters)
      -> dependency graph (IR)
      -> compatibility checking
      -> permission & information-flow analysis
      -> optimisation (dead-node elimination, approval boundaries, parallel levels)
      -> executable workflow plan (IR + diagnostics + explanation)

The same checks run on hand-written workflow specs (:func:`compile_spec`).
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from skillfusion.adapters.builtin import default_adapters
from skillfusion.adapters.registry import Adapter, AdapterRegistry
from skillfusion.compiler.conditions import ConditionError
from skillfusion.compiler.conditions import parse as parse_condition
from skillfusion.compiler.environment import check_conflicts, check_requirements
from skillfusion.compiler.ir import Edge, ErrorPolicy, Node, Workflow
from skillfusion.compiler.planner import InputSpec, Option, Planner
from skillfusion.config import Config
from skillfusion.contracts.validate import load_schema, schema_errors
from skillfusion.diagnostics import Diagnostic, error, has_errors, info, warning
from skillfusion.manifests.registry import Skill, SkillRegistry
from skillfusion.matching.intent import TaskIntent, analyze_task, score_skill
from skillfusion.runtime.executors import ExecutorRegistry, default_executors
from skillfusion.security.analyzer import SecurityReport, analyze, find_cycle, topo_order
from skillfusion.security.policy import Policy
from skillfusion.util import sha256_json

STATUS_OK = "ok"
STATUS_NEEDS_APPROVAL = "needs-approval"
STATUS_BLOCKED = "blocked"
STATUS_ERROR = "error"


@dataclass
class CompileOptions:
    goals: list[str] | None = None
    name: str | None = None
    allow_lossy: bool = True
    include_untrusted: bool = False
    deterministic_only: bool = False  # error if any step must be delegated to Claude
    approvals: set[str] = field(default_factory=set)
    timeout_s: float = 300.0


@dataclass
class CompileResult:
    status: str
    workflow: Workflow | None
    diagnostics: list[Diagnostic]
    intent: TaskIntent | None = None
    scores: list[dict[str, Any]] = field(default_factory=list)
    security: SecurityReport | None = None
    explanation: list[str] = field(default_factory=list)
    levels: list[list[str]] = field(default_factory=list)
    timings_ms: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "workflow": self.workflow.to_dict() if self.workflow else None,
            "diagnostics": [d.to_dict() for d in self.diagnostics],
            "intent": self.intent.to_dict() if self.intent else None,
            "scores": self.scores,
            "security": self.security.to_dict() if self.security else None,
            "explanation": self.explanation,
            "parallel_levels": self.levels,
            "timings_ms": self.timings_ms,
        }


def slugify(text: str, limit: int = 48) -> str:
    words = re.findall(r"[a-z0-9]+", text.lower())
    stop = {"a", "an", "the", "and", "my", "this", "of", "to", "in", "it", "create", "make", "produce", "then"}
    out: list[str] = []
    for w in (w for w in words if w not in stop):
        if len("-".join([*out, w])) > limit:
            break
        out.append(w)
    return "-".join(out) or "workflow"


def node_id_for(skill_name: str) -> str:
    s = re.sub(r"[^a-z0-9_\-]+", "-", skill_name.lower()).strip("-")
    s = s.replace("-", "_")
    return s if s and s[0].isalpha() else f"s_{s}"


def parse_input_arg(arg: str, base: Path | None = None) -> InputSpec:
    """Parse ``name[:type][!sensitivity]=value``; ``@path`` values are file/directory references."""
    if "=" not in arg:
        raise ValueError(f"input must look like name=value, got {arg!r}")
    lhs, value = arg.split("=", 1)
    sens = None
    if "!" in lhs:
        lhs, sens = lhs.split("!", 1)
    name, _, typ = lhs.partition(":")
    name = name.strip()
    if not re.fullmatch(r"[a-z][a-z0-9_]*", name):
        raise ValueError(f"invalid input name {name!r} (use lowercase letters, digits, underscore)")
    is_path = value.startswith("@")
    val: Any = value
    if is_path:
        p = Path(value[1:]).expanduser()
        if base is not None and not p.is_absolute():
            p = base / p
        p = p.resolve()
        if not p.exists():
            raise ValueError(f"input {name!r}: path does not exist: {p}")
        val = str(p)
        if not typ:
            typ = _infer_type(p)
    if not typ:
        typ = "text.plain"
    return InputSpec(name=name, type=typ.strip(), value=val, is_path=is_path, sensitivity=sens or None)


def _infer_type(p: Path) -> str:
    if p.is_dir():
        return "fs.directory"
    ext = p.suffix.lower()
    return {".csv": "text.csv", ".md": "text.markdown", ".json": "application.json", ".txt": "text.plain",
            ".pdf": "application.pdf", ".html": "text.html"}.get(ext, "fs.file")


# ------------------------------------------------------------------------------- compile


def compile_task(task: str, registry: SkillRegistry, inputs: list[InputSpec], cfg: Config | None = None,
                 options: CompileOptions | None = None, adapters: AdapterRegistry | None = None,
                 executors: ExecutorRegistry | None = None,
                 history_boost: dict[str, float] | None = None) -> CompileResult:
    opts = options or CompileOptions()
    policy = cfg.policy if cfg else Policy()
    adapters = adapters or default_adapters(registry.types)
    executors = executors or default_executors()
    timings: dict[str, float] = {}
    diags: list[Diagnostic] = []
    t0 = time.perf_counter()

    # 1. capability matching
    intent = analyze_task(task, opts.goals)
    scored = sorted((score_skill(s, intent, (history_boost or {}).get(s.qualified_name, 0.0))
                     for s in registry.all()), key=lambda x: -x.score)
    relevance = {s.skill: s.score for s in scored}
    timings["matching"] = _ms(t0)
    provided = {i.name: i for i in inputs}
    for i in inputs:
        if i.type.split("@")[0] not in registry.types:
            diags.append(error("SF202", f"input {i.name!r} has unknown type {i.type!r}", f"input:{i.name}"))
    if intent.trivial:
        diags.append(info("SF300", "task looks conversational; no skill composition needed"))
        return CompileResult(STATUS_OK, None, diags, intent, [s.__dict__ for s in scored[:5]],
                             timings_ms=timings)
    for g in intent.goals:
        if g not in registry.types:
            diags.append(error("SF203", f"goal type {g!r} is not a known artifact type"))
    if not intent.goals:
        best = scored[0] if scored and scored[0].score > 0 else None
        diags.append(error("SF301", "could not determine what the task should produce",
                           hint="Pass --goal <artifact-type> (see `skillfusion types`)"
                                + (f"; closest skill: {best.skill}" if best else "")))
        return CompileResult(STATUS_ERROR, None, diags, intent, [s.__dict__ for s in scored[:5]],
                             timings_ms=timings)
    if has_errors(diags):
        return CompileResult(STATUS_ERROR, None, diags, intent, timings_ms=timings)

    # 2. skill selection
    t1 = time.perf_counter()
    planner = Planner(registry, adapters, provided, relevance, opts.allow_lossy, opts.include_untrusted)
    plans = planner.solve_goals(intent.goals)
    timings["planning"] = _ms(t1)
    for name in planner.excluded:
        diags.append(info("SF303", f"untrusted skill '{name}' excluded from planning", name,
                          "Review it, then trust it or pass --include-untrusted."))
    for needed, names in planner.ambiguities:
        diags.append(warning("SF306", f"ambiguous provider for {needed}: {names}; chose {names[0]} "
                                      "deterministically", hint="Pin a skill with an explicit workflow spec."))

    # 3-4. contract resolution + IR construction
    wf = Workflow(name=opts.name or slugify(task), task=task)
    builder = _Builder(wf, registry, adapters, executors, opts, provided, diags)
    for goal, plan in plans.items():
        for t in plan.missing():
            diags.append(error("SF302", f"no input or skill can provide {t!r} (needed for goal {goal!r})",
                               goal, f"Supply it: --input <name>:{t}=<value or @path>"))
        if plan.kind == "missing":
            diags.append(error("SF304", f"no skill produces the requested artifact {goal!r}", goal))
            continue
        if plan.missing():
            continue
        ref = builder.realize(plan)
        wf.outputs[_output_name(ref.split('.', 1)[1], wf)] = ref
    if has_errors(diags):
        return CompileResult(STATUS_ERROR, wf, diags, intent, [s.__dict__ for s in scored[:8]],
                             explanation=_explain(plans, scored), timings_ms=timings)

    selected = [n for n in wf.nodes if n.kind == "skill"]
    wf.composition = "single-skill" if len(selected) == 1 else "multi-skill"
    if wf.composition == "single-skill":
        diags.append(info("SF305", f"one skill ('{selected[0].skill}') satisfies the task; no composition needed",
                          hint=f"Invoke /{selected[0].skill} directly, or run the 1-step workflow."))
    tags_covered = {t for n in selected for t in (registry.get(n.skill or "") or _NoSkill).manifest.tasks}
    for tag in intent.tags:
        if tag not in tags_covered and tag not in ("document", "egress", "multilingual", "data", "pdf"):
            diags.append(warning("SF307", f"requested capability '{tag}' is not explicitly covered by any "
                                          "selected skill's declared tasks"))
    result = finish(wf, registry, policy, opts, diags, executors,
                    available_tools=cfg.available_tools if cfg else None, state_dir=cfg.state_dir if cfg else None)
    result.intent = intent
    result.scores = [{"skill": s.skill, "score": s.score, "reasons": s.reasons} for s in scored[:10]]
    result.explanation = _explain(plans, scored)
    result.timings_ms = {**timings, **result.timings_ms, "total": _ms(t0)}
    return result


class _NoSkillManifest:
    tasks: list[str] = []


class _NoSkill:
    manifest = _NoSkillManifest()


def _output_name(port: str, wf: Workflow) -> str:
    base = port.replace("-", "_")
    name, i = base, 2
    while name in wf.outputs:
        name, i = f"{base}_{i}", i + 1
    return name


class _Builder:
    def __init__(self, wf: Workflow, registry: SkillRegistry, adapters: AdapterRegistry,
                 executors: ExecutorRegistry, opts: CompileOptions, provided: dict[str, InputSpec],
                 diags: list[Diagnostic]) -> None:
        self.wf, self.registry, self.adapters, self.executors = wf, registry, adapters, executors
        self.opts, self.provided, self.diags = opts, provided, diags
        self.skill_nodes: dict[str, str] = {}
        self.adapter_nodes: dict[tuple[str, str], str] = {}

    def realize(self, opt: Option) -> str:
        """Materialise an option tree into nodes/edges; returns the ``node.port`` producing it."""
        if opt.kind == "input":
            assert opt.input_name is not None
            ref = self._input_node(opt.input_name, opt.type, opt.note)
        else:
            assert opt.skill is not None and opt.out_port is not None
            nid = self._skill_node(opt)
            ref = f"{nid}.{opt.out_port}"
        for a in opt.adapters:
            ref = self._adapter_node(a, ref)
        return ref

    def _input_node(self, name: str, as_type: str, note: str) -> str:
        nid = f"in_{name}"
        if not self.wf.has_node(nid):
            spec = self.provided[name]
            self.wf.nodes.insert(0, Node(id=nid, kind="input", label=f"input {name}", executor="input",
                                         outputs={"value": spec.type}, value=spec.value,
                                         params={"is_path": spec.is_path}, sensitivity=spec.sensitivity,
                                         checkpoint=False))
            if note:
                self.diags.append(info("SF205", note, nid))
        return f"{nid}.value"

    def _skill_node(self, opt: Option) -> str:
        s = opt.skill
        assert s is not None
        if s.qualified_name in self.skill_nodes:
            return self.skill_nodes[s.qualified_name]
        nid = node_id_for(s.name)
        while self.wf.has_node(nid):
            nid += "_2"
        self.skill_nodes[s.qualified_name] = nid
        node = skill_to_node(s, nid, self.executors, self.opts.timeout_s, self.diags)
        self.wf.nodes.append(node)
        for port, sub in opt.bindings.items():
            src = self.realize(sub)
            self._edge(src, f"{nid}.{port}", node.inputs[port])
        return nid

    def _adapter_node(self, a: Adapter, src: str) -> str:
        key = (src, a.name)
        if key in self.adapter_nodes:
            return f"{self.adapter_nodes[key]}.out"
        nid = "adapt_" + a.name.replace("-", "_")
        while self.wf.has_node(nid):
            nid += "_2"
        self.adapter_nodes[key] = nid
        self.wf.nodes.append(Node(id=nid, kind="adapter", label=f"adapter {a.name}", adapter=a.name,
                                  executor=f"adapter:{a.name}", inputs={"in": a.source}, outputs={"out": a.target},
                                  required_inputs=["in"], retry_safe=True, checkpoint=True,
                                  params={"lossy": a.lossy, "preserves": list(a.preserves)}))
        self._edge(src, f"{nid}.in", a.source)
        if a.lossy:
            self.diags.append(warning("SF206", f"lossy conversion {a.source} -> {a.target}: {a.loss_note}", nid,
                                      "Pass --no-lossy to forbid lossy adapters."))
        return f"{nid}.out"

    def _edge(self, src: str, dst: str, dst_type: str) -> None:
        src_node, src_port = src.split(".", 1)
        src_type = self.wf.node(src_node).outputs[src_port]
        types = self.registry.types
        if src_type == dst_type:
            compat = "exact"
        elif types.is_subtype(src_type, dst_type):
            compat = "subtype"
        else:
            compat = "narrowed" if types.is_subtype(dst_type, src_type) else "incompatible"
        note = ""
        lossy = False
        if src_node.startswith("adapt_"):
            n = self.wf.node(src_node)
            lossy = bool(n.params.get("lossy"))
            compat = "adapter" if compat in ("exact", "subtype") else compat
        if compat == "narrowed":
            compat, note = "subtype", f"input bound by name as {dst_type}"
        self.wf.edges.append(Edge(src, dst, src_type, compat if compat != "incompatible" else "exact", lossy, note))
        if compat == "incompatible":
            self.diags.append(error("SF207", f"type mismatch on {src} -> {dst}: {src_type} is not a {dst_type}", dst))


def skill_to_node(s: Skill, nid: str, executors: ExecutorRegistry, timeout_s: float,
                  diags: list[Diagnostic]) -> Node:
    m = s.manifest
    perms = list(dict.fromkeys(m.permissions))
    executor = m.executor
    if executor.startswith("builtin:"):
        spec = executors.get(executor)
        if spec is None:
            diags.append(error("SF309", f"skill '{s.name}' names unregistered executor {executor!r}", nid,
                               "Manifests may only reference executors registered in code."))
        else:
            for p in spec.permissions:
                if p not in perms:
                    perms.append(p)
            perms = [p for p in perms if p != "model"]
    params = _resolve_params(m.params, s.record.directory)
    return Node(
        id=nid, kind="skill", label=s.qualified_name, skill=s.qualified_name, skill_sha256=s.record.content_sha256,
        executor=executor, inputs={p.name: p.type for p in m.inputs}, outputs={p.name: p.type for p in m.outputs},
        required_inputs=[p.name for p in m.inputs if p.required], params=params, permissions=perms,
        output_sensitivity=m.output_sensitivity, retry_safe=m.retry_safe,
        error_policy=ErrorPolicy(retries=1 if m.retry_safe else 0, timeout_s=timeout_s),
        trust=s.trust.value, contract=m.provenance.method,
    )


def _resolve_params(params: dict[str, Any], skill_dir: Path) -> dict[str, Any]:
    """``"@skill/<rel>"`` params resolve to files inside the skill directory only."""
    from skillfusion.util import safe_join

    out: dict[str, Any] = {}
    for k, v in params.items():
        if isinstance(v, str) and v.startswith("@skill/"):
            out[k] = str(safe_join(skill_dir, v[len("@skill/"):]))
        else:
            out[k] = v
    return out


# ------------------------------------------------------------------------------- shared checks


def finish(wf: Workflow, registry: SkillRegistry, policy: Policy, opts: CompileOptions,
           diags: list[Diagnostic], executors: ExecutorRegistry | None = None,
           available_tools: list[str] | None = None, state_dir: Path | None = None) -> CompileResult:
    t0 = time.perf_counter()
    executors = executors or default_executors()
    check_structure(wf, registry, diags)
    if has_errors(diags):
        return CompileResult(STATUS_ERROR, wf, diags, timings_ms={"checks": _ms(t0)})
    _eliminate_dead_nodes(wf, diags)
    for n in wf.nodes:
        if n.kind != "skill":
            continue
        if n.executor == "claude":
            if opts.deterministic_only:
                diags.append(error("SF310", f"step '{n.id}' needs Claude (model judgment) but deterministic-only "
                                            "mode was requested", n.id))
            else:
                diags.append(info("SF311", f"step '{n.id}' is delegated to Claude (not run by the CLI runtime)",
                                  n.id))
        if n.contract == "inferred":
            sev = error if policy.require_verified_contracts else warning
            diags.append(sev("SF312", f"contract for '{n.skill}' is inferred and unverified", n.id,
                             "Review it: skillfusion inspect --emit-manifest " + str(n.skill)))
        s = registry.get(n.skill or "")
        if s and available_tools is not None:
            missing = [t for t in s.manifest.tools if t.split("(")[0] not in available_tools]
            if missing:
                diags.append(error("SF308", f"tools not available in this environment: {missing}", n.id))
        if s:
            check_requirements(n.id, s, registry, diags, state_dir)
    check_conflicts(wf, registry, diags)
    sec = analyze(wf, policy, opts.approvals)
    diags.extend(sec.diagnostics)
    _insert_approval_nodes(wf, sec)
    wf.approvals_required = [a.to_dict() for a in sec.approvals]
    accept: list[str] = []
    for n in wf.nodes:
        s = registry.get(n.skill or "") if n.skill else None
        if s:
            for a in s.manifest.acceptance:
                if a not in accept:
                    accept.append(a)
    for a in ("outputs_exist", "schemas_valid", "provenance_consistent"):
        if a not in accept:
            accept.append(a)
    wf.acceptance = accept
    wf.provenance = {
        "compiler": "skillfusion", "registry_fingerprint": registry.fingerprint(),
        "policy_fingerprint": sha256_json(policy.to_dict()),
        "skills": {n.skill: n.skill_sha256 for n in wf.nodes if n.kind == "skill"},
    }
    errs = validate_ir(wf)
    for e in errs:
        diags.append(error("SF320", f"generated IR fails schema validation: {e}"))
    levels = parallel_levels(wf)
    if has_errors(diags):
        status = STATUS_BLOCKED if sec.blocked and not _non_security_errors(diags) else STATUS_ERROR
    elif sec.blocked:
        status = STATUS_BLOCKED
    elif sec.pending_node_approvals:
        status = STATUS_NEEDS_APPROVAL
    else:
        status = STATUS_OK
    return CompileResult(status, wf, diags, security=sec, levels=levels, timings_ms={"checks": _ms(t0)})


def _non_security_errors(diags: list[Diagnostic]) -> bool:
    return any(d.severity.value == "error" and not d.code.startswith("SF4") for d in diags)


def check_structure(wf: Workflow, registry: SkillRegistry, diags: list[Diagnostic]) -> None:
    ids = [n.id for n in wf.nodes]
    dupes = {i for i in ids if ids.count(i) > 1}
    for d in sorted(dupes):
        diags.append(error("SF313", f"duplicate node id {d!r}", d))
    types = registry.types
    bound: dict[str, list[str]] = {}
    for e in wf.edges:
        for ref in (e.source, e.target):
            if not wf.has_node(ref.split(".", 1)[0]):
                diags.append(error("SF314", f"edge references unknown node in {ref!r}", ref))
        if not wf.has_node(e.source_node) or not wf.has_node(e.target_node):
            continue
        src, dst = wf.node(e.source_node), wf.node(e.target_node)
        st, dt = src.outputs.get(e.source_port), dst.inputs.get(e.target_port)
        if st is None:
            diags.append(error("SF315", f"{e.source_node} has no output port {e.source_port!r}", e.source))
            continue
        if dt is None:
            diags.append(error("SF315", f"{e.target_node} has no input port {e.target_port!r}", e.target))
            continue
        for t in (st, dt):
            if t.split("@")[0] not in types:
                diags.append(error("SF201", f"unknown artifact type {t!r}", e.target))
        if types.version_conflict(st, dt):
            diags.append(error("SF208", f"incompatible contract versions {st} -> {dt}", e.target))
        elif not types.is_subtype(st, dt) and not (e.note and types.is_subtype(dt, st)):
            diags.append(error("SF207", f"type mismatch on {e.source} -> {e.target}: {st} is not a {dt}",
                               e.target, "Insert an adapter or use a compatible skill."))
        bound.setdefault(e.target, []).append(e.source)
    for tgt, srcs in bound.items():
        if len(srcs) > 1:
            diags.append(error("SF316", f"ambiguous data mapping: {tgt} is fed by {srcs}", tgt,
                               "Each input port must have exactly one source."))
    for n in wf.nodes:
        for port in n.required_inputs:
            if f"{n.id}.{port}" not in bound:
                diags.append(error("SF317", f"required input {n.id}.{port} ({n.inputs.get(port)}) is not connected",
                                   n.id, "Provide it with --input or add a producing step."))
    for n in wf.nodes:
        if not n.condition:
            continue
        try:
            cond = parse_condition(n.condition)
        except ConditionError as exc:
            diags.append(error("SF332", f"invalid condition on {n.id}: {exc}", n.id))
            continue
        if n.kind != "skill" or cond.port not in n.inputs:
            diags.append(error("SF332", f"condition on {n.id} refers to {cond.port!r}, which is not one of its "
                                        f"input ports {sorted(n.inputs)}", n.id))
    for name, ref in wf.outputs.items():
        nid, _, port = ref.partition(".")
        if not wf.has_node(nid) or port not in wf.node(nid).outputs:
            diags.append(error("SF318", f"workflow output {name!r} references missing {ref!r}"))
    cyc = find_cycle(wf)
    if cyc:
        diags.append(error("SF319", "cyclic dependency: " + " -> ".join(cyc), cyc[0],
                           "Workflows must be acyclic (DAG)."))


def _eliminate_dead_nodes(wf: Workflow, diags: list[Diagnostic]) -> None:
    needed: set[str] = {ref.split(".", 1)[0] for ref in wf.outputs.values()}
    frontier = list(needed)
    while frontier:
        cur = frontier.pop()
        for e in wf.incoming(cur):
            if e.source_node not in needed:
                needed.add(e.source_node)
                frontier.append(e.source_node)
    dead = [n.id for n in wf.nodes if n.id not in needed and n.kind != "approval"]
    if dead:
        wf.nodes = [n for n in wf.nodes if n.id not in dead]
        wf.edges = [e for e in wf.edges if e.source_node not in dead and e.target_node not in dead]
        diags.append(info("SF321", f"removed unused steps: {dead}"))


def _insert_approval_nodes(wf: Workflow, sec: SecurityReport) -> None:
    wf.nodes = [n for n in wf.nodes if n.kind != "approval"]
    for n in wf.nodes:
        n.requires_approval = []
    for a in sec.approvals:
        if a.kind != "node":
            continue
        target = wf.node(a.node)
        target.requires_approval.append(a.token)
        wf.nodes.append(Node(id=f"approve_{a.node}", kind="approval", label=f"approval for {a.node}",
                             executor="approval", params={"token": a.token, "reasons": a.reasons},
                             checkpoint=True))


def parallel_levels(wf: Workflow) -> list[list[str]]:
    order = topo_order(wf)
    if order is None:
        return []
    level: dict[str, int] = {}
    for nid in order:
        preds = wf.predecessors(nid)
        level[nid] = 1 + max((level[p] for p in preds if p in level), default=-1)
    out: list[list[str]] = []
    for nid, lv in level.items():
        while len(out) <= lv:
            out.append([])
        out[lv].append(nid)
    return [sorted(x) for x in out]


def validate_ir(wf: Workflow) -> list[str]:
    return schema_errors(wf.to_dict(), load_schema("ir"))


def _explain(plans: dict[str, Option], scored: list[Any]) -> list[str]:
    lines: list[str] = []

    def walk(opt: Option, need: str, depth: int) -> None:
        pad = "  " * depth
        if opt.kind == "input":
            via = f" via {[a.name for a in opt.adapters]}" if opt.adapters else ""
            lines.append(f"{pad}- {need}: user input '{opt.input_name}'{via}")
        elif opt.kind == "missing":
            lines.append(f"{pad}- {need}: MISSING (no input or skill provides it)")
        else:
            assert opt.skill is not None
            alts = ", ".join(f"{n} ({c})" for n, c in opt.alternatives[:3]) or "none"
            via = f", adapted via {[a.name for a in opt.adapters]}" if opt.adapters else ""
            lines.append(f"{pad}- {need}: skill '{opt.skill.qualified_name}' port '{opt.out_port}' "
                         f"(cost {opt.cost}{via}; alternatives: {alts})")
            for port, sub in opt.bindings.items():
                walk(sub, f"{opt.skill.name}.{port}", depth + 1)

    for goal, opt in plans.items():
        lines.append(f"goal {goal}:")
        walk(opt, goal, 1)
    return lines


def _ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000.0, 3)


# ------------------------------------------------------------------------------- explicit specs


def compile_spec(spec: dict[str, Any], registry: SkillRegistry, cfg: Config | None = None,
                 options: CompileOptions | None = None, base_dir: Path | None = None,
                 adapters: AdapterRegistry | None = None) -> CompileResult:
    """Compile a hand-written workflow spec::

        {"name": "my-flow",
         "inputs": {"topic": {"type": "text.topic", "value": "..."}},
         "steps": [{"id": "research", "skill": "research-assistant",
                    "inputs": {"topic": "$inputs.topic"}},
                   {"id": "deck", "skill": "presentation-generator",
                    "inputs": {"outline": "research.findings"}}],
         "outputs": {"deck": "deck.slides"}}

    Type mismatches are bridged with registered adapters when a safe chain exists.
    """
    opts = options or CompileOptions()
    policy = cfg.policy if cfg else Policy()
    adapters = adapters or default_adapters(registry.types)
    executors = default_executors()
    diags: list[Diagnostic] = []
    name = str(spec.get("name") or "workflow")
    wf = Workflow(name=name, task=str(spec.get("task", "")))
    for iname, ispec in (spec.get("inputs") or {}).items():
        val = ispec.get("value")
        is_path = bool(ispec.get("path"))
        if is_path:
            p = Path(str(ispec["path"]))
            val = str((base_dir / p).resolve() if base_dir and not p.is_absolute() else p.resolve())
        wf.nodes.append(Node(id=f"in_{iname}", kind="input", label=f"input {iname}", executor="input",
                             outputs={"value": str(ispec.get("type", "text.plain"))}, value=val,
                             params={"is_path": is_path}, sensitivity=ispec.get("sensitivity"),
                             checkpoint=False))
    builder = _Builder(wf, registry, adapters, executors, opts, {}, diags)
    pending: list[tuple[str, str, str]] = []
    for step in spec.get("steps") or []:
        sid, sname = str(step.get("id", "")), str(step.get("skill", ""))
        s = registry.get(sname)
        if s is None:
            diags.append(error("SF322", f"step {sid!r}: unknown skill {sname!r}", sid))
            continue
        node = skill_to_node(s, sid, executors, opts.timeout_s, diags)
        if step.get("when"):
            node.condition = str(step["when"])
        wf.nodes.append(node)
        for port, ref in (step.get("inputs") or {}).items():
            src = f"in_{ref[len('$inputs.'):]}.value" if str(ref).startswith("$inputs.") else str(ref)
            pending.append((src, f"{sid}.{port}", node.inputs.get(port, "any")))
    for src, dst, dst_type in pending:
        src_node, _, src_port = src.partition(".")
        if not wf.has_node(src_node) or src_port not in wf.node(src_node).outputs:
            diags.append(error("SF314", f"step input {dst} references unknown output {src!r}", dst))
            continue
        st = wf.node(src_node).outputs[src_port]
        if dst.split(".", 1)[1] not in wf.node(dst.split(".", 1)[0]).inputs:
            diags.append(error("SF315", f"{dst.split('.', 1)[0]} has no input port {dst.split('.', 1)[1]!r}", dst))
            continue
        if not registry.types.is_subtype(st, dst_type) and not registry.types.version_conflict(st, dst_type):
            chain = adapters.chain(st, dst_type, allow_lossy=opts.allow_lossy)
            if chain:
                for a in chain:
                    src = builder._adapter_node(a, src)
        wf.edges.append(Edge(src, dst, wf.node(src.split(".", 1)[0]).outputs[src.split(".", 1)[1]],
                             "adapter" if src.startswith("adapt_") else
                             ("exact" if st == dst_type else "subtype")))
    wf.outputs = {str(k): str(v) for k, v in (spec.get("outputs") or {}).items()}
    if has_errors(diags):
        return CompileResult(STATUS_ERROR, wf, diags)
    res = finish(wf, registry, policy, opts, diags, executors,
                 available_tools=cfg.available_tools if cfg else None, state_dir=cfg.state_dir if cfg else None)
    return res
