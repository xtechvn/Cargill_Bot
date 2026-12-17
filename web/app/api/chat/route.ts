import { requireIdentity } from "../../../cursor/identity";
import { handleChat } from "../../../lib/agent";

export const dynamic = "force-dynamic";

export async function POST(request: Request) {
  const identity = await requireIdentity(request);
  if (identity instanceof Response) return identity;

  const body = (await request.json()) as {
    message?: string;
    thread_id?: string;
    auto_approve?: boolean;
  };
  if (!body.message?.trim() || !body.thread_id?.trim()) {
    return Response.json({ error: "message và thread_id bắt buộc" }, { status: 400 });
  }

  const result = await handleChat({
    message: body.message.trim(),
    threadId: body.thread_id,
    ownerSub: identity.sub,
    autoApprove: Boolean(body.auto_approve),
  });

  return Response.json(result, {
    headers: { "cache-control": "private, no-store" },
  });
}
