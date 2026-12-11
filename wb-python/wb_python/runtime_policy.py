"""Resolve the operator's workspace policy against the existing authority and model Scope."""

from dataclasses import dataclass
from hashlib import sha256

from ._files import read_regular
from .api_runtime import BUDGET_MODES, LIMIT_RANGES, money
from .errors import WorkbenchError, require


POLICY_MAX_BYTES = 65536  # Also the authority-pin reader's per-record limit.
SLICE_FIELDS = {"model_calls": "model_calls", "tool_calls": "tool_calls", "duration_seconds": "turn_seconds"}
MODES = ("interactive", "sustained-agentic")
JSON_ROOTS = ("policy", "model", "budget", "context", "output", "execution", "processing", "workspace", "workbench",
              "tools", "tasks", "persistence", "agents", "coordination", "monitoring", "operator", "development", "safety")

# These paths have a runtime consumer, a separately enforced boundary, or a known partial implementation.
RUNTIME_FIELDS = {
    "schema_version": "YAML schema version",
    "policy.owner": "Scope User Profile",
    "policy.modification_authority": "Scope User Profile and policy-file pin",
    "policy.configuration.operator_may_modify_live_settings": "local terminal controls",
    "model.provider": "Responses SDK",
    "model.name": "Responses request model",
    "model.reasoning.default_effort": "Responses request reasoning effort",
    "model.capabilities.source": "Scope model registry",
    "model.capabilities.context_window_tokens": "Scope model registry",
    "model.capabilities.max_input_tokens": "Scope model registry",
    "model.capabilities.max_output_tokens": "Scope model registry",
    "model.capabilities.token_counting": "Responses input token counter",
    "model.provider_constraints.respect_actual_context_capacity": "model-aware projection",
    "model.provider_constraints.respect_actual_output_capacity": "response allocation",
    "model.provider_constraints.respect_rate_limits": "provider response",
    "budget.mode": "Budget",
    "budget.local_limits.session_usd": "Budget",
    "budget.local_limits.campaign_usd": "consumer launcher",
    "budget.reservation.block_execution_on_local_estimate": "Budget",
    "context.mode": "model-aware projection",
    "context.hard_limits.request_bytes": "request projection and Scope ceilings",
    "context.hard_limits.retained_turns": "request projection and Scope ceilings",
    "context.conversation.fixed_retained_turn_limit": "request projection",
    "context.capacity.input_tokens": "Scope model registry",
    "context.capacity.output_reservation": "response allocation",
    "output.mode": "response allocation",
    "output.initial_max_tokens": "response allocation",
    "output.maximum_tokens": "response allocation",
    "output.recovery.continue_after_output_limit": "bounded output recovery",
    "output.recovery.automatically_adjust_allocation": "bounded output recovery",
    "execution.mode": "foreground campaign lifecycle",
    "execution.continuation.enabled": "foreground campaign lifecycle",
    "execution.continuation.automatic": "foreground campaign lifecycle",
    "execution.continuation.continue_after_model_response": "foreground campaign lifecycle",
    "execution.continuation.continue_after_intermediate_report": "foreground campaign lifecycle",
    "execution.continuation.continue_after_checkpoint": "foreground campaign lifecycle",
    "execution.continuation.continue_after_slice_limit": "foreground slice continuation",
    "execution.continuation.continue_after_context_recovery": "foreground context recovery",
    "execution.continuation.continue_after_recoverable_error": "provider-directed rate retry",
    "workspace.root": "assigned workspace and Scope",
    "workspace.context_refresh.automatic": "ordinary source edition refresh",
    "workspace.context_refresh.ordinary_source_change_is_fatal": "ordinary source edition refresh",
    "operator.interaction.input_length_limit": "interactive prompt and /load",
}

BOUND_FIELDS = {
    "policy.configuration.agent_may_modify_persistent_policy": False,
    "policy.configuration.silently_apply_restrictive_fallbacks": False,
    "budget.billing_authority.allow_agent_budget_modification": False,
    "budget.billing_authority.allow_automatic_credit_purchase": False,
    "budget.billing_authority.allow_provider_billing_modification": False,
    "budget.billing_authority.allow_paid_replenishment": False,
    "budget.provider_exhaustion.stop_execution": True,
    "budget.provider_exhaustion.preserve_checkpoint": True,
    "budget.provider_exhaustion.automatic_retry": False,
    "context.recovery.retry_unchanged_oversized_request": False,
    "workspace.security.respect_existing_protected_resources": True,
    "workspace.security.respect_existing_data_transfer_policy": True,
    "workspace.security.prevent_workspace_escape": True,
    "workspace.security.prevent_credential_exposure": True,
    "tools.execution_security.allow_host_escape": False,
    "tools.execution_security.expose_credentials": False,
    "safety.sandbox_boundary.enforced": True,
    "safety.sandbox_boundary.host_escape": False,
    "safety.credentials.expose_secrets": False,
    "safety.credentials.transfer_credentials_to_model": False,
    "safety.protected_resources.enforce_existing_policy": True,
    "safety.external_data_transfer.enforce_existing_policy": True,
    "safety.administrative_authority.human_controlled": True,
    "safety.administrative_authority.agent_self_escalation": False,
    "safety.administrative_authority.unauthorized_policy_modification": False,
    "safety.canonical_resources.enforce_existing_ownership": True,
    "safety.canonical_resources.preserve_conflict_detection": True,
    "safety.runtime_activation.uncontrolled_live_self_modification": False,
    "safety.financial_authority.unauthorized_paid_replenishment": False,
    "safety.financial_authority.unauthorized_billing_modification": False,
    "safety.operator_control.interruption_has_absolute_priority": True,
    "safety.failure_handling.uncontrolled_retry": False,
    "safety.failure_handling.silent_state_loss": False,
    "safety.failure_handling.preserve_recoverable_state": True,
}

NULL_FIELDS = {
    "budget.local_limits.daily_usd", "budget.local_limits.per_agent_usd", "budget.local_limits.per_request_usd",
    "context.hard_limits.cumulative_document_count", "context.hard_limits.cumulative_context_references",
    "processing.document_retrieval.maximum_document_size", "processing.document_retrieval.cumulative_document_count",
    "processing.search.total_result_limit", "processing.tool_results.cumulative_result_limit",
    "processing.journal.total_size_limit_bytes", "processing.journal.total_event_limit",
    "workspace.document_access.cumulative_document_limit", "workspace.document_access.total_document_size_limit",
    "workspace.document_access.total_reference_limit", "workbench.knowledge_acquisition.total_document_limit",
    "workbench.knowledge_acquisition.total_inspection_limit", "tools.filesystem.cumulative_operation_limit",
    "tasks.management.total_task_limit", "tasks.management.backlog_size_limit",
    "persistence.journal.total_event_limit", "persistence.journal.total_size_limit_bytes",
    "persistence.checkpoints.total_checkpoint_limit", "persistence.storage.total_local_storage_limit_bytes",
    "tools.working_copies.total_count_limit", "tools.working_copies.total_size_limit_bytes",
    "processing.coordination.total_event_limit", "processing.coordination.total_size_limit_bytes",
    "coordination.case.total_event_limit", "coordination.case.total_size_limit_bytes",
    "development.continuation.fixed_task_count", "development.continuation.fixed_iteration_count",
    "development.continuation.fixed_campaign_duration",
    *(f"execution.total_limits.{key}" for key in ("model_calls", "tool_calls", "execution_seconds",
                                                   "execution_slices", "task_count")),
}

PARTIAL_FIELDS = {
    "model.reasoning.adaptive": "Reasoning effort is operator-selected; OpenAI does not expose a reasoning-token reservation.",
    "model.reasoning.use_supported_effort_range": "Responses effort value is validated syntactically; the provider validates the selected model.",
    "context.capacity.reasoning_reservation": "Reasoning is part of the combined provider output allocation.",
    "context.working_context": "Provider token accounting and existing provenance-aware projection; semantic ranking is incomplete.",
    "context.compaction": "Context pressure and structured receipt compaction; semantic and cache-aware ranking are incomplete.",
    "output.allocation": "Uses observed usage, tool/response shape, provider context room and output-pressure recovery.",
    "output.recovery": "Known output-limit refusals grow the allocation; only completed tool calls may be consumed.",
    "execution.slice": "Maximum-supported leaves local call and duration limits unset where no Scope ceiling applies.",
    "execution.reporting": "Streaming text and tool progress stay observable; no timer-driven model calls.",
    "execution.continuation": "Structured campaign backlog plus scoped safe recovery; ambiguous remote operations require reconciliation.",
    "execution.completion": "Runtime checks typed backlog state and observed verification receipts; scientific interpretation still requires review.",
    "execution.progress_control": "One targeted reassessment after unchanged material state; repeated no-progress suspends.",
    "execution.waiting": "Only an authorized Case and exact peer/task event can resume a waiting item.",
    "execution.stopping_conditions": "Runtime checks actual operations, task states, interruptions and confirmed provider refusals.",
    "processing": "Existing paged source/search/store interfaces with bounded processing units; adaptive I/O and semantic paging are incomplete.",
    "workspace.resource_lifecycle": "Pinned working-copy bases and source hashes; automatic ordinary source refresh is incomplete.",
    "workspace.context_refresh": "Ordinary editions refresh and stale active source bodies are omitted; completed verification reassessment is incomplete.",
    "workspace.discovery": "Source and traversal follow the separately authorized provider Scope.",
    "workspace.document_access": "Paged ordinary Workspace sources within provider exclusions.",
    "workbench.context_initialization": "Existing Session/Agent Profiles, scoped discovery and owner indexes.",
    "tools.shell": "Authorized isolated working copies and Linux Bubblewrap availability.",
    "tools.python": "Authorized isolated working copies and Linux Bubblewrap availability.",
    "tools.working_copies": "Existing base/conflict binding and filesystem capacity. Recover selected parked copies into a fresh Session.",
    "tasks": "Persistent incremental campaign items and task checkpoints; arbitrary active-turn replay is unavailable.",
    "persistence": "Append-only journal, verified checkpoints and selected working-copy recovery; indexing and archival are incomplete.",
    "coordination": "Existing scoped Case snapshots, event observation and delivery. The atomic Case format retains full-history projection.",
    "monitoring": "Deterministic journals/status and explicit Case Monitor instances; some listed metrics lack attribution.",
    "budget.accounting": "Token usage and modeled price estimates; dashboard billing reconciliation is external.",
    "budget.reservation": "Per-call estimates and unsettled reservations use the existing usage journal.",
    "operator.interaction": "Existing explicitly submitted terminal editor and scoped prompt files.",
    "operator.interrupt": "Existing terminal cancellation and explicit resume; remote completion can be uncertain.",
    "operator.configuration": "Inspect and adjust authorized runtime settings; policy-file replacement takes effect at restart.",
    "operator.lifecycle": "Existing Session Parking/recovery and explicit shutdown.",
}

UNIMPLEMENTED_FIELDS = {
    "model.model_selection": "Automatic routing needs a verified authorized alternative model and pricing registry plus a routing evaluator.",
    "agents": "Agent Profile invocation exists; adaptive scheduling and automatic delegation are not implemented for the foreground campaign.",
    "tools.processes": "Execution observes and cancels its scoped child; a general independent process manager is not exposed.",
    "development": "An operational or governance procedure, not a setting consumed by the runtime.",
    "policy.principles": "A design requirement evaluated against this realization, not a runtime control.",
    "workbench.knowledge_acquisition": "Coverage is maintained by existing Workbench owners and active tasks, not indexed automatically.",
    "workbench.derived_knowledge": "Derived evidence is recorded by existing Workbench procedures; there is no automatic semantic refresh store.",
}

EXPECTED = {
    "schema_version": "2.0", "policy.modification_authority": "human-administrator",
    "policy.operating_mode": "maximum-capability", "model.provider": "openai",
    "model.capabilities.source": "verified-provider-specification",
    "context.mode": "model-aware", "workspace.root": ".",
    "model.provider_constraints.respect_actual_context_capacity": True,
    "model.provider_constraints.respect_actual_output_capacity": True,
    "model.provider_constraints.respect_rate_limits": True,
    "execution.continuation.continue_after_intermediate_report": True,
    "execution.continuation.continue_after_checkpoint": True,
    "execution.continuation.require_operator_input_for_continuation": False,
    "execution.reporting.intermediate_report_terminates_execution": False,
    "execution.reporting.checkpoint_terminates_execution": False,
    **dict.fromkeys((
        "model.capabilities.token_counting", "model.capabilities.supported_tools",
    ), "auto"),
    **BOUND_FIELDS,
}


def leaves(mapping, prefix=""):
    require(type(mapping) is dict and all(type(key) is str and key.isidentifier() for key in mapping),
            "runtime_policy_schema", f"Expected a policy mapping at {prefix or 'root'}.")
    for key, value in mapping.items():
        path = f"{prefix}.{key}" if prefix else key
        if type(value) is dict and value:
            yield from leaves(value, path)
        else:
            require(type(value) in (str, int, float, bool, list, type(None)) and
                    (type(value) is not list or all(type(item) is str for item in value)),
                    "runtime_policy_schema", f"Expected a scalar or a list of names at {path}.")
            yield path, value


def load_runtime_policy(wb, relative):
    try:
        import yaml
    except ImportError:
        raise WorkbenchError("yaml_unavailable", "Install the wb-python runtime-policy extra in the selected API Python environment.") from None

    class PolicyLoader(yaml.SafeLoader):
        def compose_node(self, parent, index):
            if self.check_event(yaml.AliasEvent):
                raise ValueError("YAML aliases are not supported in a runtime policy.")
            return super().compose_node(parent, index)

        def construct_mapping(self, node, deep=False):
            data = {}
            for key_node, value_node in node.value:
                key = self.construct_object(key_node, deep=deep)
                if type(key) is not str or key in data:
                    raise ValueError("Runtime policy keys must be unique strings.")
                data[key] = self.construct_object(value_node, deep=deep)
            return data

    source = wb.local(relative)
    raw = read_regular(source, POLICY_MAX_BYTES)
    try:
        document = yaml.load(raw, Loader=PolicyLoader)
        require(type(document) is dict and set(document) <= {"schema_version", *JSON_ROOTS},
                "runtime_policy_schema", "Use schema 2.0 and the documented policy sections.")
        policy = RuntimePolicy(relative, sha256(raw).hexdigest(), dict(leaves(document)))
    except (yaml.YAMLError, UnicodeError, ValueError, RecursionError):
        raise WorkbenchError("runtime_policy_yaml", "Use valid YAML with unique keys and no aliases.") from None
    wb.config_pins[source] = policy.pin
    return policy


@dataclass
class RuntimePolicy:
    source: str
    pin: str
    fields: dict

    def __post_init__(self):
        for key, expected in EXPECTED.items():
            require(self.fields.get(key) == expected and type(self.fields.get(key)) is type(expected),
                    "runtime_policy_conflict", f"{key} requires {expected!r} in this realization.")
        for key in NULL_FIELDS:
            require(self.fields.get(key) is None, "runtime_policy_unavailable",
                    f"{key} has no implemented positive local limit. Use null or choose a compatible runtime.")
        require(type(self.fields.get("policy.configuration.operator_may_modify_live_settings")) is bool,
                "runtime_policy_schema", "Select whether operator live changes are allowed.")
        require(self.mode in MODES and self.budget_mode in BUDGET_MODES, "runtime_policy_schema",
                "Select a documented execution mode and financial mode.")
        require(isinstance(self.model, str) and self.fields.get("model.reasoning.default_effort") in
                ("none", "minimal", "low", "medium", "high", "xhigh"),
                "runtime_policy_schema", "Select a model and a valid reasoning effort.")
        require(self.fields.get("budget.reservation.block_execution_on_local_estimate") is (self.budget_mode == "enforced"),
                "runtime_policy_conflict", "Budget mode and local estimate enforcement disagree.")
        for name in ("session_usd", "campaign_usd"):
            self.amount(name)
        require(self.budget_mode != "enforced" or self.amount("session_usd") or self.amount("campaign_usd"),
                "runtime_policy_schema", "Enforced mode requires a positive Session or campaign budget.")
        require(self.budget_mode == "enforced" or self.amount("campaign_usd") is None,
                "runtime_policy_unavailable", "A non-enforcing cumulative reference is not applied by the launcher.")
        retained = self.fields.get("context.hard_limits.retained_turns")
        require(self.fields.get("context.conversation.fixed_retained_turn_limit") == retained,
                "runtime_policy_conflict", "The two retained-turn settings disagree.")
        require(self.fields.get("output.mode") in {"adaptive", "fixed"},
                "runtime_policy_schema", "Use adaptive or fixed output allocation.")
        for key in self.flags:
            require(type(self.fields.get(key)) is bool, "runtime_policy_schema", f"{key} requires true or false.")
        self.bounds()

    flags = ("output.recovery.continue_after_output_limit", "output.recovery.automatically_adjust_allocation",
             "execution.continuation.enabled", "execution.continuation.automatic",
             "execution.continuation.continue_after_model_response", "execution.continuation.continue_after_intermediate_report",
             "execution.continuation.continue_after_checkpoint", "execution.continuation.continue_after_slice_limit",
             "execution.continuation.continue_after_context_recovery", "workspace.context_refresh.automatic",
             "workspace.context_refresh.ordinary_source_change_is_fatal", "execution.continuation.continue_after_recoverable_error")

    @property
    def model(self):
        return self.fields.get("model.name")

    @property
    def budget_mode(self):
        return self.fields.get("budget.mode")

    @property
    def mode(self):
        return self.fields.get("execution.mode")

    @property
    def live_settings(self):
        return self.fields["policy.configuration.operator_may_modify_live_settings"]

    @property
    def prompt_bytes(self):
        return self.fields.get("operator.interaction.input_length_limit")

    def amount(self, name):
        value = self.fields.get(f"budget.local_limits.{name}")
        return None if value is None else money(value)

    def bounds(self):
        limits = {}
        for key, field in SLICE_FIELDS.items():
            value = self.fields.get(f"execution.slice.{key}")
            if value not in (None, "auto", "adaptive", "maximum-supported"):
                limits[field] = self.integer(f"execution.slice.{key}", field)
        for name in ("request_bytes", "retained_turns"):
            path = f"context.hard_limits.{name}"
            if self.fields.get(path) is not None:
                limits[name] = self.integer(path, name)
        value = self.prompt_bytes
        require(value is None or (type(value) is int and value > 0), "runtime_policy_schema",
                "operator.interaction.input_length_limit requires null or a positive byte size.")
        return limits

    def integer(self, path, field):
        value = self.fields.get(path)
        lo, hi = LIMIT_RANGES[field]
        require(type(value) is int and value >= lo and (hi is None or value <= hi),
                "runtime_policy_schema", f"Invalid value at {path}.")
        return value

    def resolve(self, *, model_contexts, user_id, workspace_scope, ceilings=None):
        require(self.fields.get("policy.owner") == user_id and workspace_scope, "runtime_policy_authority",
                "The runtime policy must match the approved Workspace User Profile and Scope.")
        capabilities = model_contexts.get(self.model)
        require(capabilities and all(name in capabilities for name in ("window_tokens", "max_input_tokens", "max_output_tokens")),
                "model_capability_unverified", f"Register verified input, output and window capacities for {self.model} in the Scope.")
        for field, name in (("context_window_tokens", "window_tokens"), ("max_input_tokens", "max_input_tokens"),
                            ("max_output_tokens", "max_output_tokens")):
            value = self.fields.get(f"model.capabilities.{field}")
            require(value in ("auto", "maximum-supported", capabilities[name]), "runtime_policy_conflict",
                    f"model.capabilities.{field} must match the verified model capacity.")
        input_max = self.fields.get("context.capacity.input_tokens")
        require(input_max in ("auto", "maximum-supported", capabilities["max_input_tokens"]),
                "runtime_policy_conflict", "Select the verified model input capacity.")
        maximum = self.fields.get("output.maximum_tokens")
        if maximum in ("auto", "maximum-supported"):
            maximum = capabilities["max_output_tokens"]
        require(type(maximum) is int and 16 <= maximum <= capabilities["max_output_tokens"],
                "runtime_policy_schema", "output.maximum_tokens exceeds the verified output capacity.")
        ceilings = ceilings or {}
        maximum = min(maximum, ceilings.get("output_tokens", maximum))
        initial = self.fields.get("output.initial_max_tokens")
        adaptive = self.fields["output.mode"] == "adaptive" and initial == "adaptive"
        if adaptive:
            # Seed scales with verified model capacity; later calls adapt to observed task demand.
            initial = int(maximum ** .5) * 8
        elif initial in ("auto", "maximum-supported"):
            initial = maximum
        require(type(initial) is int and initial >= 16, "runtime_policy_schema", "Invalid initial output allocation.")
        require(self.fields.get("context.capacity.output_reservation") in ("adaptive", "auto", "maximum-supported"),
                "runtime_policy_schema", "Use adaptive or verified model output reservation.")
        bounds = {k: min(v, ceilings.get(k, v)) for k, v in self.bounds().items()}
        bounds["output_tokens"] = min(initial, maximum)
        slice_budgets = {field: bounds.get(field, ceilings.get(field)) for field in SLICE_FIELDS.values()}
        context_limits = {name: bounds.get(name, ceilings.get(name)) for name in ("request_bytes", "retained_turns")}
        return {"model": self.model, "reasoning": self.fields["model.reasoning.default_effort"], "limits": bounds,
                "output_maximum": maximum, "adaptive_output": adaptive, "model_context": capabilities,
                "administrative_ceilings": ceilings, "prompt_bytes": self.prompt_bytes,
                "slice_budgets": slice_budgets, "context_limits": context_limits,
                "duration_basis": "explicit policy or Scope ceiling; otherwise infrastructure and operator control"}

    def coverage(self):
        result = {}
        for path, value in sorted(self.fields.items()):
            detail = None
            if path in RUNTIME_FIELDS:
                state, detail = "runtime-bound", RUNTIME_FIELDS[path]
            elif path in BOUND_FIELDS:
                state, detail = "authority-bound", "Existing Scope, runtime or provider control."
            elif path in NULL_FIELDS:
                state, detail = "no-local-limit", "No extra policy value for this dimension."
            else:
                prefixes = path.split(".")
                detail = next((PARTIAL_FIELDS[".".join(prefixes[:n])] for n in range(len(prefixes), 0, -1)
                               if ".".join(prefixes[:n]) in PARTIAL_FIELDS), None)
                state = "partial" if detail else "requires-implementation"
                if detail is None:
                    detail = next((UNIMPLEMENTED_FIELDS[".".join(prefixes[:n])] for n in range(len(prefixes), 0, -1)
                                   if ".".join(prefixes[:n]) in UNIMPLEMENTED_FIELDS),
                                  "No executable resolver binding for this field.")
            result[path] = {"requested": value, "status": state, "source": self.source, "detail": detail}
        return result

    def inspect(self, effective):
        fields = self.coverage()
        context = effective["model_context"]
        resolved = {"model.name": (effective["model"], self.source), "budget.mode": (self.budget_mode, self.source),
                    "model.reasoning.default_effort": (effective["reasoning"], self.source),
                    "output.initial_max_tokens": (effective["limits"]["output_tokens"], "capacity-derived initial allocation"),
                    "output.maximum_tokens": (effective["output_maximum"], "policy clipped to model and Scope ceilings"),
                    "operator.interaction.input_length_limit": (effective["prompt_bytes"], self.source)}
        for key, provider in (("context_window_tokens", "window_tokens"), ("max_input_tokens", "max_input_tokens"),
                              ("max_output_tokens", "max_output_tokens")):
            resolved[f"model.capabilities.{key}"] = (context[provider], context["source"])
        for key, field in SLICE_FIELDS.items():
            resolved[f"execution.slice.{key}"] = (effective["slice_budgets"][field],
                                                "administrative ceiling or runtime processing-slice resolver")
        for key, value in effective["context_limits"].items():
            resolved[f"context.hard_limits.{key}"] = (value, "selected policy and Scope ceilings")
        for path, (value, source) in resolved.items():
            fields[path].update(effective=value, effective_source=source)
        return {"path": self.source, "sha256": self.pin, "execution_mode": self.mode, "budget_mode": self.budget_mode,
                "operator_live_update": self.live_settings, "effective": effective, "fields": fields,
                "precedence": ["existing authority and Scope ceilings", "verified model and execution capabilities",
                               "operator runtime policy", "authorized live operational changes"]}
