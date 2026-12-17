import { v4 as uuidv4 } from "uuid";
import { isReadOnly, requiresApproval, routeWithoutLlm, runTool } from "./fleet/store";
import { sql } from "./db";

export type ChatMessage = {
  role: "user" | "assistant" | "tool";
  content: string;
  tool_calls?: { name: string; args: Record<string, unknown>; id?: string }[];
  name?: string;
};

export type PendingWrite = {
  request_id: string;
  tool_name: string;
  arguments: Record<string, unknown>;
};

export type ChatResult = {
  messages: ChatMessage[];
  interrupted: boolean;
  pending_writes: PendingWrite[];
  sample_mode: boolean;
};

async function audit(
  threadId: string,
  actor: string,
  toolName: string,
  args: Record<string, unknown>,
  decision: string,
  result?: unknown,
) {
  await sql(
    `insert into audit_events (thread_id, actor, tool_name, arguments, decision, result)
     values ($1,$2,$3,$4::jsonb,$5,$6::jsonb)`,
    [
      threadId,
      actor,
      toolName,
      JSON.stringify(args),
      decision,
      result === undefined ? null : JSON.stringify(result),
    ],
  );
}

async function ensureThread(threadId: string, ownerSub: string, autoApprove: boolean) {
  await sql(
    `insert into chat_threads (id, owner_sub, auto_approve)
     values ($1,$2,$3)
     on conflict (id) do update set auto_approve = excluded.auto_approve`,
    [threadId, ownerSub, autoApprove],
  );
}

export async function handleChat(opts: {
  message: string;
  threadId: string;
  ownerSub: string;
  autoApprove: boolean;
}): Promise<ChatResult> {
  const { message, threadId, ownerSub, autoApprove } = opts;
  await ensureThread(threadId, ownerSub, autoApprove);
  await sql(
    `insert into chat_messages (thread_id, role, content) values ($1,'user',$2)`,
    [threadId, message],
  );

  const apiKey = process.env.LLM_API_KEY?.trim() ?? "";
  const sampleMode = apiKey === "";
  const out: ChatMessage[] = [];

  // Sample / no-key path: deterministic router over fleet sample data
  if (sampleMode) {
    const routed = routeWithoutLlm(message);
    out.push({ role: "assistant", content: routed.reply });
    if (!routed.tool) {
      return { messages: out, interrupted: false, pending_writes: [], sample_mode: true };
    }
    const { name, arguments: args } = routed.tool;
    if (requiresApproval(name) && !autoApprove) {
      const requestId = uuidv4();
      await sql(
        `insert into pending_writes (request_id, thread_id, tool_name, arguments)
         values ($1,$2,$3,$4::jsonb)`,
        [requestId, threadId, name, JSON.stringify(args)],
      );
      await audit(threadId, ownerSub, name, args, "pending");
      const pending = [{ request_id: requestId, tool_name: name, arguments: args }];
      out.push({
        role: "assistant",
        content: "",
        tool_calls: [{ name, args, id: requestId }],
      });
      return { messages: out, interrupted: true, pending_writes: pending, sample_mode: true };
    }
    const decision = autoApprove && !isReadOnly(name) ? "auto_approve_session" : "auto_read";
    const result = runTool(name, args);
    await audit(threadId, ownerSub, name, args, decision, result);
    await audit(threadId, ownerSub, name, args, "executed", result);
    out.push({
      role: "tool",
      name,
      content: JSON.stringify(result, null, 2),
    });
    out.push({
      role: "assistant",
      content: formatToolSummary(name, result),
    });
    await sql(
      `insert into chat_messages (thread_id, role, content) values ($1,'assistant',$2)`,
      [threadId, out[out.length - 1].content],
    );
    return { messages: out, interrupted: false, pending_writes: [], sample_mode: true };
  }

  // Real LLM path (OpenAI-compatible / xAI)
  const baseUrl = (process.env.LLM_BASE_URL ?? "https://api.x.ai/v1").replace(/\/$/, "");
  const model = process.env.LLM_MODEL ?? "grok-2-latest";
  const tools = toolSchemas();
  const completion = await fetch(`${baseUrl}/chat/completions`, {
    method: "POST",
    headers: {
      authorization: `Bearer ${apiKey}`,
      "content-type": "application/json",
    },
    body: JSON.stringify({
      model,
      temperature: 0.3,
      messages: [
        {
          role: "system",
          content:
            "Bạn là trợ lý của anh Cường cho quản lý xe nhà máy cám lợn. Trả lời tiếng Việt. Dùng tool khi cần.",
        },
        { role: "user", content: message },
      ],
      tools,
      tool_choice: "auto",
    }),
  });
  if (!completion.ok) {
    const err = await completion.text();
    out.push({ role: "assistant", content: `Lỗi LLM: ${err.slice(0, 400)}` });
    return { messages: out, interrupted: false, pending_writes: [], sample_mode: false };
  }
  const payload = (await completion.json()) as {
    choices: { message: { content?: string; tool_calls?: ToolCall[] } }[];
  };
  const msg = payload.choices[0]?.message;
  if (!msg?.tool_calls?.length) {
    const text = msg?.content ?? "(không có phản hồi)";
    out.push({ role: "assistant", content: text });
    await sql(
      `insert into chat_messages (thread_id, role, content) values ($1,'assistant',$2)`,
      [threadId, text],
    );
    return { messages: out, interrupted: false, pending_writes: [], sample_mode: false };
  }

  const pending: PendingWrite[] = [];
  const toolResults: ChatMessage[] = [];
  out.push({
    role: "assistant",
    content: msg.content ?? "",
    tool_calls: msg.tool_calls.map((tc) => ({
      name: tc.function.name,
      args: JSON.parse(tc.function.arguments || "{}") as Record<string, unknown>,
      id: tc.id,
    })),
  });

  for (const tc of msg.tool_calls) {
    const name = tc.function.name;
    const args = JSON.parse(tc.function.arguments || "{}") as Record<string, unknown>;
    if (requiresApproval(name) && !autoApprove) {
      const requestId = uuidv4();
      await sql(
        `insert into pending_writes (request_id, thread_id, tool_name, arguments)
         values ($1,$2,$3,$4::jsonb)`,
        [requestId, threadId, name, JSON.stringify(args)],
      );
      await audit(threadId, ownerSub, name, args, "pending");
      pending.push({ request_id: requestId, tool_name: name, arguments: args });
      continue;
    }
    const decision = autoApprove && !isReadOnly(name) ? "auto_approve_session" : "auto_read";
    // CRITICAL: write never runs without approval unless autoApprove
    if (requiresApproval(name) && !autoApprove) {
      throw new Error(`Invariant: write ${name} without approval`);
    }
    const result = runTool(name, args);
    await audit(threadId, ownerSub, name, args, decision, result);
    await audit(threadId, ownerSub, name, args, "executed", result);
    toolResults.push({ role: "tool", name, content: JSON.stringify(result, null, 2) });
  }

  out.push(...toolResults);
  if (pending.length) {
    return { messages: out, interrupted: true, pending_writes: pending, sample_mode: false };
  }
  if (toolResults.length) {
    const summary = toolResults.map((t) => formatToolSummary(t.name!, JSON.parse(t.content))).join(
      "\n",
    );
    out.push({ role: "assistant", content: summary });
  }
  return { messages: out, interrupted: false, pending_writes: [], sample_mode: false };
}

export async function resumeApprovals(opts: {
  threadId: string;
  ownerSub: string;
  decisions: {
    kind: "approve" | "reject" | "edit";
    request_id: string;
    reason?: string;
    arguments?: Record<string, unknown>;
  }[];
}): Promise<ChatResult> {
  const out: ChatMessage[] = [];
  for (const d of opts.decisions) {
    const rows = await sql<{
      request_id: string;
      tool_name: string;
      arguments: Record<string, unknown> | string;
    }>(`select request_id, tool_name, arguments from pending_writes where request_id = $1 and thread_id = $2`, [
      d.request_id,
      opts.threadId,
    ]);
    const row = rows[0];
    if (!row) continue;
    const originalArgs =
      typeof row.arguments === "string" ? JSON.parse(row.arguments) : row.arguments;

    await sql(`delete from pending_writes where request_id = $1`, [d.request_id]);

    if (d.kind === "reject") {
      await audit(opts.threadId, opts.ownerSub, row.tool_name, originalArgs, "rejected", {
        reason: d.reason,
      });
      out.push({
        role: "tool",
        name: row.tool_name,
        content: JSON.stringify({ status: "rejected", reason: d.reason ?? "Từ chối" }),
      });
      continue;
    }

    const args = d.kind === "edit" && d.arguments ? d.arguments : originalArgs;
    await audit(
      opts.threadId,
      opts.ownerSub,
      row.tool_name,
      args,
      d.kind === "edit" ? "edited" : "approved",
    );
    // Invariant gate: only execute after approval event recorded
    if (requiresApproval(row.tool_name)) {
      // approval event exists above — proceed
    }
    const result = runTool(row.tool_name, args);
    await audit(opts.threadId, opts.ownerSub, row.tool_name, args, "executed", result);
    out.push({
      role: "tool",
      name: row.tool_name,
      content: JSON.stringify(result, null, 2),
    });
    out.push({
      role: "assistant",
      content: formatToolSummary(row.tool_name, result),
    });
  }
  return { messages: out, interrupted: false, pending_writes: [], sample_mode: false };
}

function formatToolSummary(name: string, result: unknown): string {
  const text = JSON.stringify(result, null, 2);
  return `Kết quả \`${name}\`:\n\`\`\`json\n${text.slice(0, 3500)}\n\`\`\``;
}

type ToolCall = {
  id: string;
  function: { name: string; arguments: string };
};

function toolSchemas() {
  const names = [
    "list_vehicles",
    "search_vehicles",
    "get_vehicle",
    "create_vehicle",
    "update_vehicle",
    "list_drivers",
    "search_drivers",
    "get_driver",
    "create_driver",
    "update_driver",
    "list_trips",
    "search_trips",
    "get_trip",
    "create_trip",
    "update_trip",
    "list_maintenance",
    "get_maintenance",
    "create_maintenance",
    "update_maintenance",
  ];
  return names.map((name) => ({
    type: "function",
    function: {
      name,
      description: `Fleet tool ${name}`,
      parameters: { type: "object", additionalProperties: true },
    },
  }));
}
