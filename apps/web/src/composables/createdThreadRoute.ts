import type { Router } from "vue-router";
import type { SessionState } from "@/composables/useSession";

const created = new WeakMap<SessionState, { id: string; epoch: number }>();

export async function routeToCreatedThread(router: Router, session: SessionState, id: string) {
  const entry = { id, epoch: session.sessionEpoch.value };
  created.set(session, entry);
  try {
    await router.replace({ name: "chat-thread", params: { threadId: id } });
    return router.currentRoute.value.params["threadId"] === id;
  } finally {
    if (created.get(session) === entry) created.delete(session);
  }
}

export function isCreatedThread(session: SessionState, id: unknown) {
  const entry = created.get(session);
  return entry !== undefined && entry.id === id && entry.epoch === session.sessionEpoch.value
    && session.status.value === "authenticated" && !session.protectedBlocked.value;
}
