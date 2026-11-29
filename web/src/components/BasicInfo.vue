<script setup>
import ReportList from './ReportList.vue'

defineProps({
  overview: { type: Object, default: null },
  code: { type: String, required: true },
})
</script>

<template>
  <section class="card">
    <h2>基本信息与年报</h2>
    <table v-if="overview">
      <tbody>
        <tr>
          <td>代码</td>
          <td>{{ overview.code }}</td>
        </tr>
        <tr>
          <td>名称</td>
          <td>{{ overview.name || '—' }}</td>
        </tr>
        <tr>
          <td>市场</td>
          <td>{{ overview.market === 'a' ? 'A 股' : overview.market.toUpperCase() }}</td>
        </tr>
        <tr>
          <td>申万行业</td>
          <td>
            {{ overview.industry?.sw1 || '—' }} / {{ overview.industry?.sw2 || '—' }} /
            {{ overview.industry?.sw3 || '—' }}
          </td>
        </tr>
        <tr>
          <td>支持模块</td>
          <td>{{ (overview.supported_kinds || []).join('、') }}</td>
        </tr>
      </tbody>
    </table>
    <ReportList :code="code" />
  </section>
</template>
