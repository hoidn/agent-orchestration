"""Code-owned managed profiles and their checked terminal JSON input."""

from dataclasses import replace
from hashlib import sha256

from orchestrator.contracts.prompt_json_shape import render_terminal_contract_block
from orchestrator.providers.executor import ProviderExecutor
from orchestrator.providers.registry import ProviderRegistry, ProviderSessionRefusal
from orchestrator.providers.types import RestrictedProfile, WAIT_PROFILE

from .effect_inputs import _PreflightRefusal


def _lead_providers(sites, authority):
    for scope, origins in authority.scope_origins.items():
        candidates = authority.scope_allocations.get(scope)
        if candidates:
            yield from sorted({sites[identity]["provider"] for identity in candidates})
        else:
            yield from origins


class PiRestricted:
    """Closed-input Pi profile. Question and steer capabilities belong to other transports."""

    def preflight_program(self, program, classes):
        from .machine import site_nodes

        sites = site_nodes(program)
        for provider in _lead_providers(sites, classes.authority):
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
    def _require_provider(name, profile=RestrictedProfile.PI_JSON_V1):
        try:
            ProviderExecutor.restricted_preflight(ProviderRegistry(), name, profile)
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
    if profile == RestrictedProfile.CODEX_SKILL_V1:
        parts = {**resolved.input_parts, "live_profile": "sha256:" + sha256(profile.encode()).hexdigest()}
        return replace(resolved, input_parts=parts, restricted_profile=profile)
    provider = provider_terminal_input(resolved.provider, resolved.provider_node, profile, marker)
    return replace(resolved, provider=provider, input_parts={**resolved.input_parts, **provider.input_parts},
                   restricted_profile=profile)


def provider_terminal_input(resolved, node, profile, marker):
    if resolved.canonical_cut is None or resolved.expected_outputs:
        raise _PreflightRefusal("live_result_channel_unavailable", "managed terminal requires closed typed output")
    task = resolved.canonical_cut.task_slice.decode("utf-8")
    if resolved.wait_evidence is not None:
        if profile != WAIT_PROFILE:
            raise _PreflightRefusal("live_profile_unsupported", "timing requires the tool-free Pi profile")
        task += "\n\nUntrusted evidence (JSON data):\n" + resolved.wait_evidence
    result_contract = render_terminal_contract_block(node["contract"], node["result"])
    prompt = (f"{task}\n\nReturn one JSON value as the final reply.\n"
              f"Attempt marker: {marker}\n\n{result_contract}")
    parts = {"prompt": "sha256:" + sha256(prompt.encode()).hexdigest(),
             "live_profile": "sha256:" + sha256(profile.encode()).hexdigest()}
    return replace(resolved, prompt=prompt, digested_prompt=prompt,
                   input_parts={**resolved.input_parts, **parts}, restricted_profile=profile)


class IntegratedManagedAdapter:
    """Private integrated transport selector. Public admission belongs to the owner CLI."""

    def __init__(self, *, codex_capabilities=None):
        capabilities = frozenset({"question", "reply", "steer"})
        self.pi = PiRestricted()
        self.skills = {}
        self.codex_capabilities = capabilities if codex_capabilities is None else capabilities & codex_capabilities

    def preflight_program(self, program, classes, *, workspace=None):
        from .machine import _ScopeAllocations, site_nodes

        sites = site_nodes(program)
        scopes = classes.authority.scope_origins
        allocations = {allocation for possible in classes.authority.scope_allocations.values() for allocation in possible}
        for provider in _lead_providers(sites, classes.authority):
            self.pi._require_provider(provider, RestrictedProfile.PI_SCOPED_LEAD_V1)
        for timer in classes.authority.timers.values():
            if timer.target:
                target = sites[timer.target]
                providers = (target["provider"],) if target["class"] == "provider" else target["origins"]
                if timer.command:
                    if not self.supports_skill_steer(target, timer.command):
                        raise _PreflightRefusal("live_profile_unsupported", "native skill steering is unavailable")
                elif "steer" not in self.codex_capabilities or any(self._is_pi(name) for name in providers):
                    raise _PreflightRefusal("live_profile_unsupported", "timer target requires exact-turn steering")
            if timer.checker:
                self._preflight_skill(sites[timer.checker], workspace)
        turns = _ScopeAllocations(program).turns
        managed_agents = allocations.copy()
        for identity, node in sites.items():
            managed = identity in classes.authority.managed or any(identity.startswith(f"{scope} / body / ") for scope in scopes)
            self._preflight_site(identity, node, managed, allocations)
            if managed and identity in turns:
                managed_agents.update(turns[identity])
        for identity in managed_agents:
            if not {"model", "effort"} <= sites[identity]["policy"].keys():
                raise _PreflightRefusal("live_profile_unsupported", "managed agents require explicit model and effort")

    def supports_skill_start(self, node):
        return all(name in {"codex", "codex_metered"} for name in node["origins"])

    def supports_skill_steer(self, target, command):
        return False

    def _preflight_skill(self, node, workspace):
        if not self.supports_skill_start(node):
            raise _PreflightRefusal("live_profile_unsupported", "native checker skill starts are unavailable")
        for name in node["origins"]:
            self.pi._require_provider(name, RestrictedProfile.CODEX_SKILL_V1)
        from orchestrator.providers.bundled.live_codex import safe_skill_argument, skill_file

        command = node["prompt"]["slash_command"]
        if node["inputs"]:
            argument = node["inputs"][0][2]
            if argument["k"] == "lit" and not safe_skill_argument(argument["v"]):
                raise _PreflightRefusal("live_profile_unsupported", "unsafe checker skill argument")
        try:
            digest = skill_file(workspace, command)[2]
            if self.skills.setdefault(command, digest) != digest:
                raise _PreflightRefusal("live_profile_unsupported", "checker skill changed after preflight")
        except (OSError, ValueError, TypeError) as exc:
            raise _PreflightRefusal("live_profile_unsupported", "checker requires a confined local skill") from exc

    def _preflight_site(self, identity, node, managed, allocations):
        if node.get("timing_role") == "monitor" and "slash_command" in node["prompt"]:
            return
        if node.get("timing_role") in {"predicate", "monitor"}:
            self.pi._require_checked_result(node)
            for name in node["origins"]:
                self.pi._require_provider(name)
            return
        if node["class"] == "provider" and managed:
            self._require_codex(node["provider"])
            self.pi._require_checked_result(node)
            self._require_codex_policy(node["policy"])
        elif node["class"] == "agent_turn" and not node.get("service"):
            if managed:
                self.pi._require_checked_result(node)
                for name in node["origins"]:
                    self._require_worker(name)
            elif allocations and any(self._is_pi(name) for name in node["origins"]):
                self.pi._require_checked_result(node)

    def preflight(self, *, node, resolved):
        if node.get("timing_role") == "monitor" and "slash_command" in node["prompt"]:
            self.pi._require_provider(resolved.agent.provider, RestrictedProfile.CODEX_SKILL_V1)
            self._require_codex_policy(resolved.provider.policy)
            if not self.supports_skill_start(node) or self.skills.get(node["prompt"]["slash_command"]) != resolved.input_parts.get("live_skill"):
                raise _PreflightRefusal("live_profile_unsupported", "checker skill changed after preflight")
            return
        if node["class"] == "lead_scope" or (node["class"] == "agent_turn" and self._is_pi(resolved.agent.provider)):
            self.pi.preflight(node=node, resolved=resolved)
            return
        self.pi._require_checked_result(node)
        provider = resolved if node["class"] == "provider" else resolved.provider
        self._require_codex(node["provider"] if node["class"] == "provider" else resolved.agent.provider)
        self._require_codex_policy(provider.policy)

    @staticmethod
    def _is_pi(name):
        return name in {"pi", "pi_metered"}

    def _require_worker(self, name):
        (self.pi._require_provider if self._is_pi(name) else self._require_codex)(name)

    @staticmethod
    def _require_codex(name):
        try:
            ProviderExecutor.restricted_preflight(ProviderRegistry(), name, RestrictedProfile.CODEX_MANAGED_V1)
        except ProviderSessionRefusal as exc:
            raise _PreflightRefusal(exc.code, str(exc)) from exc

    @staticmethod
    def _require_codex_policy(policy):
        if not {"model", "effort"} <= set(policy) or {"fork_session", "continue_session"} & set(policy):
            raise _PreflightRefusal("live_profile_unsupported", "managed Codex requires explicit model and effort on a checked call")

    def checked_profile(self, node, resolved, *, restricted):
        if node.get("timing_role") == "monitor" and "slash_command" in node["prompt"] and not restricted:
            return RestrictedProfile.CODEX_SKILL_V1.value
        if node.get("timing_role") in {"predicate", "monitor"} and not self._is_pi(resolved.agent.provider):
            raise _PreflightRefusal("live_profile_unsupported", "timing requires the tool-free Pi profile")
        if node.get("timing_role") in {"predicate", "monitor"} and restricted:
            raise _PreflightRefusal("live_profile_unsupported", "timing cannot use a lead allocation")
        if node["class"] == "lead_scope":
            return RestrictedProfile.PI_SCOPED_LEAD_V1.value
        if node["class"] == "agent_turn" and self._is_pi(resolved.agent.provider):
            if restricted:
                self.pi._require_provider(resolved.agent.provider, RestrictedProfile.PI_SCOPED_LEAD_V1)
                return RestrictedProfile.PI_SCOPED_LEAD_V1.value
            return RestrictedProfile.PI_JSON_V1.value
        return RestrictedProfile.CODEX_MANAGED_V1.value

    def capabilities(self, attempt):
        if attempt.resolved.restricted_profile == RestrictedProfile.CODEX_MANAGED_V1:
            return self.codex_capabilities
        if attempt.resolved.restricted_profile == RestrictedProfile.PI_SCOPED_LEAD_V1:
            return ("scoped_steer",)
        return ()

    def perform(self, attempt, channel):
        from .effect_execution import perform_external
        from .confined_dispatch import EFFECT_UNSUPPORTED, ConfinedDispatchRefusal

        if attempt.confined is not None:
            raise ConfinedDispatchRefusal(EFFECT_UNSUPPORTED)
        if channel.profile == RestrictedProfile.CODEX_SKILL_V1:
            outcome = perform_external(attempt)
            channel.register(1, outcome.agent_turn[0].position.turn_id)
            return outcome
        if channel.profile != RestrictedProfile.CODEX_MANAGED_V1:
            outcome = self.pi.perform(attempt, channel)
            if outcome.steering_proposals and not attempt.recovered:
                _offer_pi_proposals(attempt, channel, outcome)
            return outcome
        return perform_external(attempt)

    @staticmethod
    def reconcile_delivery(delivery, *, attempt):
        if getattr(attempt.resolved, "restricted_profile", None) != RestrictedProfile.CODEX_MANAGED_V1:
            return None
        from .live_codex import reconcile_delivery

        return reconcile_delivery(delivery, attempt)


def _offer_pi_proposals(attempt, channel, outcome):
    from .live_interaction import Steer
    from .live_protocol import checked_terminal_json, native_delivery_key
    from .providers import ProviderPerformerError

    try:
        checked_terminal_json(outcome.terminal_json, attempt.node["result"])
    except ProviderPerformerError:
        return  # The writer records the invalid result through normal publication.
    for proposal in outcome.steering_proposals:
        nonce = native_delivery_key(channel.key, proposal.call_id, "pi-scoped-steer")
        channel.steer(proposal.selection, Steer(nonce, proposal.text))
