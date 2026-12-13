// Pi 0.84.2 lifecycle evidence: no conversation content leaves the native session.
import { appendFileSync } from "node:fs";

export default function (pi) {
    const path = process.env.ORCHESTRATOR_PI_INTERACTIVE_EVENTS;
    if (!path) throw new Error("missing ORC interactive lifecycle path");
    const write = (kind, ctx, extra = {}) => appendFileSync(path, JSON.stringify({
        version: 1, kind, session_id: ctx.sessionManager.getSessionId(),
        file: ctx.sessionManager.getSessionFile() ?? null, ...extra,
    }) + "\n", { mode: 0o600 });
    pi.on("session_start", (event, ctx) => write("session_start", ctx, { reason: event.reason }));
    pi.on("before_agent_start", (_event, ctx) => write("start", ctx));
    pi.on("agent_settled", (_event, ctx) => write("settled", ctx, {
        idle: ctx.isIdle(), pending: ctx.hasPendingMessages(),
    }));
    pi.on("session_before_compact", (_event, ctx) => write("busy", ctx));
    pi.on("session_compact", (_event, ctx) => write("settled", ctx, {
        idle: ctx.isIdle(), pending: ctx.hasPendingMessages(),
    }));
    pi.on("session_tree", (_event, ctx) => write("session_tree", ctx));
    pi.on("session_shutdown", (event, ctx) => write("session_shutdown", ctx, { reason: event.reason }));
}
