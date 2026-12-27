// This tool only returns a proposal. The ORC writer owns its destination and delivery.
const name = "orc_steer";
const selection = { type: "string", minLength: 1, maxLength: 128 };
const text = { type: "string", minLength: 1, maxLength: 8192 };
const valid = (value, max) => typeof value === "string" && value.length > 0 &&
    !value.includes("\u0000") && new TextEncoder().encode(value).length <= max &&
    !/[\uD800-\uDFFF]/u.test(value);

export default function (pi) {
    pi.registerTool({
        name,
        label: "Propose steering",
        description: "Propose plain text for one active worker using a selection key listed in steering_targets. " +
            "The writer validates the proposal after the final reply. This tool cannot confirm delivery.",
        parameters: {
            type: "object",
            properties: { selection, text },
            required: ["selection", "text"],
            additionalProperties: false,
        },
        async execute(_id, args, signal) {
            if (signal?.aborted || !args || Object.keys(args).length !== 2 ||
                !valid(args.selection, 128) || !valid(args.text, 8192)) {
                throw new Error("Invalid steering proposal");
            }
            return {
                content: [{ type: "text", text: "Steering proposal recorded for validation." }],
                details: { status: "proposed" },
            };
        },
    });
    pi.on("cache_warming_decision", () => ({ action: "stop" }));
    pi.on("session_start", () => {
        const active = pi.getActiveTools();
        const registered = pi.getAllTools();
        if (active.length === 1 && active[0] === name && registered.length === 1 && registered[0].name === name) {
            process.stderr.write('{"type":"orc.pi_scoped_lead","version":1}\n');
        } else {
            pi.setActiveTools([]);
        }
    });
}
