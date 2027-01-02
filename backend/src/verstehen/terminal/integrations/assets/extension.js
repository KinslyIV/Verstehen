import { execFile } from "node:child_process";

const config = __VERSTEHEN_CONFIG__;

function promptAction(prompt) {
  const request = prompt.toLowerCase().trim().replace(/\s+/gu, " ");
  const phrase = request
    .replace(/[.!?]+$/u, "")
    .replace(/^please /u, "")
    .replace(/, please$/u, "")
    .replace(/ for this conversation$/u, "");
  return Object.keys(config.intents).find((action) => config.intents[action].includes(phrase)) ?? "prompt";
}

async function callHook(action, ctx) {
  const sessionId = ctx.sessionManager.getSessionId();
  if (!sessionId || !ctx.cwd || ctx.agent?.kind === "sub") return undefined;
  const input = {
    session_id: sessionId,
    cwd: ctx.cwd,
    transcript_path: ctx.sessionManager.getSessionFile() ?? null,
  };
  const options = {
    encoding: "utf8",
    timeout: config.timeout * 1000,
    killSignal: "SIGKILL",
    env: { ...process.env, ...config.env },
  };
  const output = await new Promise((resolve) => {
    const child = execFile(config.command, ["agent-hook", config.agent, action], options, (error, stdout) => {
      resolve(error ? "" : stdout);
    });
    child.stdin.on("error", () => {});
    child.stdin.end(JSON.stringify(input));
  });
  if (output) {
    try {
      return JSON.parse(output);
    } catch {
      return undefined;
    }
  }
  if (Object.hasOwn(config.intents, action)) {
    return { notice: "Verstehen is unavailable." };
  }
  return undefined;
}

function notify(ctx, response) {
  if (ctx.hasUI && typeof response?.notice === "string" && response.notice) {
    ctx.ui.notify(response.notice, "info");
  }
}

export default function (pi) {
  if (Object.hasOwn(process.env, config.embeddedEnv)) return;
  const isPi = config.agent === "pi";
  if (isPi) {
    pi.registerMcpServer?.("verstehen", {
      command: config.command,
      args: ["mcp", "--native"],
      env: config.env,
      exposure: "direct",
    });
  }

  const start = async (_event, ctx) => notify(ctx, await callHook("start", ctx));
  pi.on("session_start", start);
  if (!isPi) pi.on("session_switch", start);

  pi.registerCommand("verstehen", {
    description: "Activate Verstehen, or use /verstehen off or /verstehen status",
    handler: async (args, ctx) => {
      const action = args.trim().toLowerCase() || "on";
      if (!Object.hasOwn(config.intents, action)) {
        if (ctx.hasUI) ctx.ui.notify("Usage: /verstehen [on|off|status]", "warning");
        return;
      }
      notify(ctx, await callHook(action, ctx));
    },
  });

  pi.on("input", async (event, ctx) => {
    if (event.source === "extension" || ctx.agent?.kind === "sub") return;
    const action = promptAction(event.text);
    if (action === "prompt") return;
    const response = await callHook(action, ctx);
    if (!response) return;
    notify(ctx, response);
    return isPi ? { action: "handled" } : { handled: true };
  });

  pi.on("before_agent_start", async (event, ctx) => {
    if (event.reason === "revive") return;
    const response = await callHook("prompt", ctx);
    notify(ctx, response);
    if (response?.active !== true || typeof response.instructions !== "string" || !response.instructions) return;
    return {
      systemPrompt: isPi
        ? `${event.systemPrompt}\n\n${response.instructions}`
        : [...event.systemPrompt, response.instructions],
    };
  });

  pi.on(isPi ? "agent_settled" : "agent_end", async (_event, ctx) => {
    notify(ctx, await callHook("stop", ctx));
  });
}
