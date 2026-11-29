<script setup>
import { RouterLink, RouterView } from 'vue-router'
</script>

<template>
  <header class="app-header">
    <h1><RouterLink to="/">Investment Tools</RouterLink></h1>
    <span class="hint">本地单机分析平台 · 数据来自现有 CLI 工具，非投资建议</span>
  </header>
  <RouterView />
</template>
