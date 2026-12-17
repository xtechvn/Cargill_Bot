import { getIdentity } from "../../../cursor/identity";

export const dynamic = "force-dynamic";

export async function GET(request: Request) {
  const identity = await getIdentity(request);
  if (!identity.verified) {
    return Response.json(
      { name: null, reason: identity.reason },
      { headers: { "cache-control": "private, no-store" } },
    );
  }
  return Response.json(
    {
      name: identity.name,
      email: identity.email,
      kind: identity.kind,
      simulated: identity.simulated,
    },
    { headers: { "cache-control": "private, no-store" } },
  );
}
