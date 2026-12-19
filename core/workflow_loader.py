"""
Workflow Loader - Load and manage ComfyUI workflow JSON files.

Workflow folder structure:
workflow/
├── image/
│   ├── flux.json
│   └── flux2.json
├── video/
│   ├── wan2.json
│   └── lt_long.json
└── voice/
    └── default.json
"""
import os
import json
from pathlib import Path
from typing import List, Dict, Any, Optional
import config

class WorkflowLoader:
    """Load and manage workflow JSON files from the workflow folder."""

    def __init__(self, workflow_dir: str = None):
        """
        Initialize the workflow loader.

        Args:
            workflow_dir: Path to the workflow directory (default: "workflow" in project root)
        """
        if workflow_dir is None:
            self.workflow_dir = Path(config.PROJECT_ROOT) / "workflow"
        else:
            self.workflow_dir = Path(workflow_dir)

    def list_categories(self) -> List[str]:
        """List all workflow categories (subdirectories)."""
        if not self.workflow_dir.exists():
            return []
        
        categories = []
        for item in self.workflow_dir.iterdir():
            if item.is_dir():
                categories.append(item.name)
        return sorted(categories)

    def list_workflows(self, category: str) -> List[str]:
        """List all available workflows for a given category."""
        category_dir = self.workflow_dir / category
        if not category_dir.exists():
            return []

        workflows = []
        for file in category_dir.glob("*.json"):
            workflows.append(file.name)
        return sorted(workflows)

    def load_workflow(self, category: str, filename: str) -> str:
        """Load a workflow JSON file as a string."""
        workflow_file = self.workflow_dir / category / filename

        if not workflow_file.exists():
            raise FileNotFoundError(f"Workflow not found: {workflow_file}")

        with open(workflow_file, 'r', encoding='utf-8') as f:
            return f.read()

    def save_workflow(self, category: str, filename: str, content: str):
        """Save/update a workflow JSON file."""
        # Validate JSON content
        try:
            json.loads(content)
        except json.JSONDecodeError as e:
            raise ValueError(f"Invalid JSON content: {str(e)}")

        category_dir = self.workflow_dir / category
        os.makedirs(category_dir, exist_ok=True)
        
        workflow_file = category_dir / filename
        
        with open(workflow_file, 'w', encoding='utf-8') as f:
            f.write(content)

    def get_all_workflows(self) -> List[Dict[str, str]]:
        """Get all workflows grouped by category."""
        all_workflows = []
        for category in self.list_categories():
            workflows = self.list_workflows(category)
            for filename in workflows:
                all_workflows.append({
                    "id": filename,
                    "name": filename.replace('.json', '').replace('_', ' ').title(),
                    "category": category,
                    "filename": filename
                })
        return all_workflows

# Global workflow loader instance
_workflow_loader = None

def get_workflow_loader() -> WorkflowLoader:
    """Get the global workflow loader instance."""
    global _workflow_loader
    if _workflow_loader is None:
        _workflow_loader = WorkflowLoader()
    return _workflow_loader


# Sampler node classes whose "steps" input defines the diffusion schedule
STEPS_SAMPLER_CLASSES = ("KSampler", "KSamplerAdvanced", "BasicScheduler")

# Switch-node control input names, checked in order for the baked-in selector
_SWITCH_CONTROL_KEYS = ("switch", "boolean", "condition", "selector", "index", "which")


def _switch_branch(wf_nodes: Dict[str, Any], source_inputs: Dict[str, Any]) -> str:
    """Pick the switch branch the workflow actually runs.

    The control value (e.g. MiniMax H3's "Enable Lightning LoRA" boolean) may
    be a literal or a link to a PrimitiveBoolean-style node. True follows
    ``on_true``, False follows ``on_false``; an unresolvable control keeps the
    non-lightning ``on_false`` default.
    """
    control = None
    for key in _SWITCH_CONTROL_KEYS:
        if key in source_inputs:
            control = source_inputs.get(key)
            break
    if control is None:
        return "on_false"

    if isinstance(control, bool):
        truthy = control
    elif isinstance(control, (int, float)) and control in (0, 1):
        truthy = bool(control)
    elif isinstance(control, list) and control:
        control_node = wf_nodes.get(str(control[0])) or {}
        control_value = control_node.get("inputs", {}).get("value")
        if isinstance(control_value, bool):
            truthy = control_value
        elif isinstance(control_value, (int, float)) and control_value in (0, 1):
            truthy = bool(control_value)
        else:
            return "on_false"
    else:
        return "on_false"
    return "on_true" if truthy else "on_false"


def _resolve_steps_write_target(wf_nodes: Dict[str, Any], node_id: str) -> Optional[tuple]:
    """Resolve where a steps override must be written for a sampler node.

    A literal ``steps`` input is written on the node itself; a linked input is
    traced to the primitive feeding it (following a ComfySwitchNode down the
    branch its baked-in control value selects — e.g. MiniMax H3's
    lightning-LoRA steps switch) to a PrimitiveInt-style node. Returns
    ``(write_node_id, input_key, default_value)`` or None when the chain
    cannot be resolved to a literal.
    """
    value = (wf_nodes.get(node_id) or {}).get("inputs", {}).get("steps")
    if isinstance(value, (int, float)):
        return node_id, "steps", int(value)

    seen = set()
    current_id, current_input = node_id, "steps"
    for _ in range(4):
        seen.add(current_id)
        link = (wf_nodes.get(current_id) or {}).get("inputs", {}).get(current_input)
        if not (isinstance(link, list) and link and str(link[0]) not in seen):
            return None
        source_id = str(link[0])
        source = wf_nodes.get(source_id) or {}
        source_inputs = source.get("inputs", {})
        if isinstance(source_inputs.get("steps"), (int, float)):
            return source_id, "steps", int(source_inputs["steps"])
        if isinstance(source_inputs.get("value"), (int, float)):
            return source_id, "value", int(source_inputs["value"])
        # Switch / router node: follow the branch the workflow actually uses
        if "on_false" in source_inputs or "on_true" in source_inputs:
            branch = _switch_branch(wf_nodes, source_inputs)
            if branch in source_inputs:
                current_id, current_input = source_id, branch
                continue
        return None
    return None


def detect_steps_nodes(wf_nodes: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Find the sampler nodes whose ``steps`` input can be overridden.

    Returns targets ``{"node_id", "write_node_id", "input_key", "default"}`` in
    workflow order. ``[steps]``-title-tagged nodes win over the heuristic;
    otherwise every KSampler / KSamplerAdvanced / BasicScheduler-class node
    carrying a steps input (literal or traced link) becomes a target. An empty
    list means the workflow has no overridable steps.
    """
    if not isinstance(wf_nodes, dict):
        return []
    tagged, heuristic = [], []
    for node_id, node in wf_nodes.items():
        if not isinstance(node, dict):
            continue
        inputs = node.get("inputs")
        if not isinstance(inputs, dict):
            continue
        title = str((node.get("_meta") or {}).get("title") or "").lower()
        class_type = str(node.get("class_type") or "")
        is_tagged = "[steps]" in title
        if is_tagged:
            # A tag on a primitive node marks its "value" input directly
            if isinstance(inputs.get("steps"), (int, float)) or isinstance(inputs.get("steps"), list):
                resolved = _resolve_steps_write_target(wf_nodes, node_id)
            elif isinstance(inputs.get("value"), (int, float)):
                resolved = (node_id, "value", int(inputs["value"]))
            else:
                resolved = None
        else:
            if "steps" not in inputs:
                continue
            # Sampler/scheduler-ish classes: the classic trio plus custom
            # nodes like ACEStepSampler / MMAudioSampler / AnyFlow2Sigmas
            # (a steps input is required regardless, so broad matching is
            # harmless)
            if class_type not in STEPS_SAMPLER_CLASSES and not any(
                    s in class_type for s in ("Sampler", "Scheduler", "Sigmas")):
                continue
            resolved = _resolve_steps_write_target(wf_nodes, node_id)
        if not resolved:
            continue
        write_node_id, input_key, default = resolved
        target = {"node_id": node_id, "write_node_id": write_node_id,
                  "input_key": input_key, "default": int(default)}
        (tagged if is_tagged else heuristic).append(target)
    return tagged or heuristic


def inject_steps(workflow: Dict[str, Any], steps_targets: Optional[List[Dict[str, Any]]], steps: Optional[int]) -> bool:
    """Write a steps override into a workflow's sampler nodes (API-format dict).

    ``steps_targets`` comes from :func:`detect_steps_nodes`. Literal ``steps``
    inputs are written in place; linked ones are written into the primitive
    node feeding them. KSamplerAdvanced-style stage splits driven by
    ``start_at_step``/``end_at_step`` (e.g. the Wan 2.2 high/low-noise pair)
    are rescaled proportionally so every stage keeps covering the full
    schedule. A None steps leaves the workflow untouched (the JSON's baked-in
    steps run). Returns True when a value was written.
    """
    if steps is None or not steps_targets:
        return False
    new_steps = max(1, int(steps))
    written = False
    for target in steps_targets:
        if not isinstance(target, dict):
            continue
        write_node_id = target.get("write_node_id")
        input_key = target.get("input_key") or "steps"
        node = workflow.get(write_node_id)
        if not isinstance(node, dict):
            continue
        inputs = node.setdefault("inputs", {})
        if input_key not in inputs:
            continue
        # Scale from the node's CURRENT steps value (not the discovery-time
        # default) so re-injecting an already-rescaled workflow never drifts
        old_value = inputs.get(input_key)
        inputs[input_key] = new_steps
        written = True

        # Rescale the stage split of two-stage samplers so both stages still
        # cover the full schedule (start 0-2 / end 2-4 of 4 becomes 0-4 / 4-8
        # of 8, etc.)
        if input_key == "steps" and isinstance(old_value, (int, float)) and old_value > 0 and new_steps != old_value:
            sampler_inputs = (workflow.get(target.get("node_id")) or node).setdefault("inputs", {})
            if (isinstance(sampler_inputs.get("start_at_step"), (int, float))
                    and isinstance(sampler_inputs.get("end_at_step"), (int, float))):
                ratio = new_steps / float(old_value)
                new_start = min(new_steps, int(round(sampler_inputs["start_at_step"] * ratio)))
                new_end = min(new_steps, max(new_start, int(round(sampler_inputs["end_at_step"] * ratio))))
                sampler_inputs["start_at_step"] = new_start
                sampler_inputs["end_at_step"] = new_end
    return written


def inject_seed(workflow: Dict[str, Any], seed_node_id: Optional[str], seed: Optional[int]) -> bool:
    """Write a seed into a workflow's seed node (API-format dict).

    The seed node is identified by the workflow config's ``seed_node_id``
    (discovered from a ``[seed]`` title tag or class heuristics). Input name
    resolution follows ComfyUI conventions: ``noise_seed`` (KSamplerAdvanced /
    RandomNoise graphs) first, then ``seed``, then ``value`` (the FLFI2V
    fallback). Returns True when a value was written.

    A None seed leaves the workflow untouched (the JSON's baked-in seed runs).
    """
    if seed is None or not seed_node_id or seed_node_id not in workflow:
        return False

    node = workflow.get(seed_node_id)
    if not isinstance(node, dict):
        return False
    inputs = node.setdefault("inputs", {})
    for key in ("noise_seed", "seed", "value"):
        if key in inputs:
            inputs[key] = int(seed)
            return True
    # No known seed input — default to "seed" so the node still receives it
    inputs["seed"] = int(seed)
    return True
