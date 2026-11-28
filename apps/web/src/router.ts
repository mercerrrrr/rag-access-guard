import {
  createRouter,
  createWebHistory,
  type RouteRecordRaw,
  type RouterHistory,
} from "vue-router";

import { isCreatedThread } from "@/composables/createdThreadRoute";
import { sessionApi } from "@/api/session";
import { createSessionState, type SessionState } from "@/composables/useSession";
import { safeReturnPath } from "@/routePaths";

const sectionRoutes: RouteRecordRaw[] = [
  {
    path: "/chat",
    name: "chat",
    component: () => import("@/views/ChatView.vue"),
    meta: {
      chat: true,
      contextTitle: "Источники ответа",
      contextMessage:
        "Источники появятся после ответа с проверяемым происхождением.",
    },
  },
  {
    path: "/chat/:threadId",
    name: "chat-thread",
    component: () => import("@/views/ChatView.vue"),
    meta: { chat: true, contextTitle: "Источники ответа" },
  },
  {
    path: "/documents",
    name: "documents",
    component: () => import("@/views/DocumentsView.vue"),
  },
  {
    path: "/access",
    name: "access",
    meta: { adminOnly: true },
    component: () => import("@/views/PermissionsView.vue"),
  },
  {
    path: "/audit",
    name: "audit",
    meta: { adminOnly: true },
    component: () => import("@/views/AuditView.vue"),
  },
];

const developmentRoutes: RouteRecordRaw[] = import.meta.env.DEV
  ? [
      {
        path: "/__design-system",
        name: "design-system",
        component: () => import("@/dev/DesignSystemPreview.vue"),
      },
    ]
  : [];

const routes: RouteRecordRaw[] = [
  { path: "/login", name: "login", component: () => import("@/views/LoginView.vue") },
  { path: "/", redirect: "/chat" },
  ...sectionRoutes,
  ...developmentRoutes,
  { path: "/:pathMatch(.*)*", redirect: "/chat" },
];

export const createAppRouter = (
  history: RouterHistory = createWebHistory(import.meta.env.BASE_URL),
  session: SessionState = createSessionState(sessionApi),
) => {
  const router = createRouter({
    history,
    routes,
  });
  router.beforeEach(async (to, from) => {
    if (import.meta.env.DEV && to.name === "design-system") return;
    // Naming the empty thread just created by this session must keep its first submission mounted.
    const ownsNewRoute = from.name === "chat" && to.name === "chat-thread"
      && isCreatedThread(session, to.params["threadId"]);
    if (!ownsNewRoute && (session.status.value === "loading" || to.name !== "login")) await session.refresh();
    if (to.name === "login") {
      if (session.status.value === "authenticated") return safeReturnPath(to.query["returnTo"]);
      return;
    }
    if (session.status.value !== "authenticated") {
      return { name: "login", query: { returnTo: safeReturnPath(to.path) } };
    }
    if (to.meta.adminOnly && !session.user.value?.is_admin) return "/chat";
  });
  router.afterEach((to) => {
    document.title = to.name === "login" ? "Вход — Помощник по базе знаний" : "Помощник по базе знаний";
  });
  return router;
};
