"""Code-owned access and terminal JSON for a checked Pi session allocation."""

from dataclasses import replace
from hashlib import sha256

from orchestrator.contracts.prompt_json_shape import render_terminal_contract_block
from orchestrator.providers.executor import ProviderExecutor
from orchestrator.providers.registry import ProviderRegistry, ProviderSessionRefusal
from orchestrator.providers.types import RestrictedProfile

from .effect_inputs import _PreflightRefusal


class PiRestricted:
    """Closed-input Pi profile. Question and steer capabilities belong to other transports."""

    def preflight_program(self, program, classes):
        from .machine import site_nodes

        sites = site_nodes(program)
        for origins in classes.authority.scope_origins.values():
            for provider in origins:
                self._require_provider(provider)
        candidates = {allocation for possible in classes.authority.scope_allocations.values() for allocation in possible}
        for identity, node in sites.items():
            managed = identity in classes.authority.managed or any(
                identity.startswith(f"{scope} / body / ") for scope in classes.authority.scope_origins)
            if node["class"] == "provider" and managed:
                raise _PreflightRefusal("live_profile_unsupported", "Pi profile requires a checked session allocation")
            if node["class"] == "agent_turn":
                self._preflight_turn(node, managed, bool(candidates))
            if identity in candidates and "model" not in node["policy"]:
                raise _PreflightRefusal("live_profile_unsupported", "restricted Pi allocation requires a model")

    def _preflight_turn(self, node, managed, has_lead):
        # A provider shared with a lead can be reached through an alias or before scope entry.
        if not managed and not has_lead:
            return
        if node.get("service"):
            return
        if managed:
            for name in node["origins"]:
                self._require_provider(name)
        if managed or any(name in {"pi", "pi_metered"} for name in node["origins"]):
            self._require_checked_result(node)

    def preflight(self, *, node, resolved):
        if node["class"] == "lead_scope":
            self._require_provider(resolved.provider)
            return
        if node["class"] != "agent_turn":
            raise _PreflightRefusal("live_profile_unsupported", "Pi profile requires a checked session allocation")
        self._require_checked_result(node)
        self._require_provider(resolved.agent.provider)

    @staticmethod
    def _require_provider(name):
        try:
            ProviderExecutor.restricted_preflight(ProviderRegistry(), name, RestrictedProfile.PI_JSON_V1)
        except ProviderSessionRefusal as exc:
            raise _PreflightRefusal(exc.code, str(exc)) from exc

    @staticmethod
    def _require_checked_result(node):
        prompt = node.get("prompt") or {}
        if (not node.get("contract") or node.get("result_mode") == "text" or "slash_command" in prompt
                or any(fill.get("output_role") == "required_string_file" for fill in prompt.get("fills", ()))):
            raise _PreflightRefusal("live_result_channel_unavailable", "restricted turn requires a checked JSON result")

    def checked_profile(self, node, resolved, *, restricted):
        return RestrictedProfile.PI_JSON_V1.value

    def perform(self, attempt, channel):
        from .effect_execution import perform_external

        outcome = perform_external(attempt)
        channel.register(1, outcome.agent_turn.position.turn_id)
        return outcome


def terminal_input(resolved, profile, marker):
    """Pin the actual restricted prompt and its result carriage at start."""
    task = resolved.provider.canonical_cut.task_slice.decode("utf-8")
    node = resolved.provider_node
    result_contract = render_terminal_contract_block(node["contract"], node["result"])
    prompt = (f"{task}\n\nReturn one JSON value as the final reply.\n"
              f"Attempt marker: {marker}\n\n{result_contract}")
    parts = {"prompt": "sha256:" + sha256(prompt.encode()).hexdigest(),
             "live_profile": "sha256:" + sha256(profile.encode()).hexdigest()}
    provider = replace(resolved.provider, prompt=prompt, digested_prompt=prompt,
                       input_parts={**resolved.provider.input_parts, **parts})
    return replace(resolved, provider=provider, input_parts={**resolved.input_parts, **parts}, restricted_profile=profile)
