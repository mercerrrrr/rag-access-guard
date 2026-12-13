<script setup lang="ts">
import { computed, ref } from "vue";
import { useRoute } from "vue-router";

import AboutSystemDialog from "@/components/AboutSystemDialog.vue";
import ActionIcon from "@/components/ActionIcon.vue";
import BookMark from "@/components/BookMark.vue";
import NavigationIcon from "@/components/NavigationIcon.vue";
import { useSession } from "@/composables/sessionContext";

const props = withDefaults(defineProps<{ showContext?: boolean }>(), { showContext: true });
const route = useRoute();
const session = useSession();
const aboutOpen = ref(false);

const navigationItems = [
  { label: "Чат", to: "/chat", icon: "chat" },
  { label: "Документы", to: "/documents", icon: "documents" },
  { label: "Доступ", to: "/access", icon: "access" },
  { label: "Аудит", to: "/audit", icon: "audit" },
] as const;
const visibleItems = computed(() => navigationItems.filter((item) =>
  session.user.value?.is_admin || item.to === "/chat" || item.to === "/documents"));

const contextTitle = computed(() => props.showContext ? route.meta.contextTitle : undefined);
const contextMessage = computed(() => route.meta.contextMessage);
</script>

<template>
  <a
    class="skip-link"
    href="#main-content"
  >К содержанию</a>

  <div
    class="app-shell"
    :class="{ 'app-shell--with-context': contextTitle !== undefined }"
  >
    <aside
      class="sidebar"
      aria-label="Навигация приложения"
    >
      <nav
        class="navigation"
        aria-label="Основные разделы"
      >
        <RouterLink
          v-for="item in visibleItems"
          :key="item.to"
          class="navigation__link"
          :class="{ 'navigation__link--active': item.to === '/chat' && route.meta.chat }"
          :aria-current="route.path === item.to ? 'page' : (item.to === '/chat' && route.meta.chat ? 'location' : undefined)"
          active-class="navigation__link--active"
          :to="item.to"
        >
          <NavigationIcon :name="item.icon" />
          <span>{{ item.label }}</span>
        </RouterLink>
      </nav>
      <slot name="sidebar" />
    </aside>

    <header class="utility-header">
      <div class="utility-header__brand">
        <BookMark />
        <span class="utility-header__title">Помощник по базе знаний</span>
      </div>
      <div
        v-if="session.user.value"
        class="session-identity"
      >
        <span class="session-identity__name">{{ session.user.value.display_name }}</span>
        <button
          type="button"
          class="session-button utility-header__about"
          aria-haspopup="dialog"
          title="О системе"
          @click="aboutOpen = true"
        >
          <ActionIcon name="info" />
          <span>О системе</span>
        </button>
        <button
          type="button"
          class="session-button"
          title="Выйти"
          :disabled="session.busy.value"
          @click="session.signOut"
        >
          <ActionIcon name="exit" />
          <span>Выйти</span>
        </button>
      </div>
      <span
        v-else
        class="utility-header__meta"
      >RAG Access Guard</span>
    </header>

    <AboutSystemDialog
      v-if="aboutOpen && session.user.value && !session.protectedBlocked.value"
      @close="aboutOpen = false"
    />

    <main
      id="main-content"
      class="app-main"
      tabindex="-1"
    >
      <div
        v-if="session.message.value"
        class="session-feedback"
      >
        <p
          class="session-error"
          role="alert"
        >
          {{ session.message.value }}
        </p>
        <button
          class="session-button"
          type="button"
          @click="session.refresh"
        >
          Обновить сессию
        </button>
      </div>
      <slot />
    </main>

    <aside
      v-if="contextTitle !== undefined"
      class="context-rail"
      aria-labelledby="context-rail-title"
    >
      <div class="context-rail__header">
        <h2 id="context-rail-title">
          {{ contextTitle }}
        </h2>
      </div>
      <fluent-divider role="presentation" />
      <slot name="context">
        <p class="context-rail__empty">
          {{ contextMessage }}
        </p>
      </slot>
    </aside>
  </div>
</template>

<style
  scoped
  src="../styles/app-shell.css"
></style>

<style
  scoped
  src="../styles/app-shell-responsive.css"
></style>
