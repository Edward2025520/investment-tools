<script setup>
defineProps({
  meta: { type: Object, default: null },
})
</script>

<template>
  <span v-if="meta" class="meta">
    <span :class="['dot', meta.stale ? 'warn' : 'ok']"></span>
    {{ meta.source }}
    <span v-if="meta.fetched_at">· {{ meta.fetched_at.replace('T', ' ') }}</span>
    <span v-if="meta.quote_stale" class="warn-text">· 行情回落</span>
    <span v-if="meta.stale" class="warn-text">· 已过期</span>
  </span>
</template>
