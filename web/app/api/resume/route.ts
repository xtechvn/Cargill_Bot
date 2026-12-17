import { requireIdentity } from "../../../cursor/identity";
import { resumeApprovals } from "../../../lib/agent";

export const dynamic = "force-dynamic";

export async function POST(request: Request) {
  const identity = await requireIdentity(request);
  if (identity instanceof Response) return identity;

  const body = (await request.json()) as {
    thread_id?: string;
    decisions?: {
      kind: "approve" | "reject" | "edit";
      request_id: string;
      reason?: string;
      arguments?: Record<string, unknown>;
    }[];
  };
  if (!body.thread_id || !body.decisions?.length) {
    return Response.json({ error: "thread_id và decisions bắt buộc" }, { status: 400 });
  }

  const result = await resumeApprovals({
    threadId: body.thread_id,
    ownerSub: identity.sub,
    decisions: body.decisions,
  });

  return Response.json(result, {
    headers: { "cache-control": "private, no-store" },
  });
}
