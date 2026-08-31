<template>
  <section v-if="open" class="sheet-mask" @click.self="close">
    <div class="sheet">
      <header class="sheet-head">
        <h2>记一局</h2>
        <button class="icon-btn" type="button" @click="close">关闭</button>
      </header>

      <div class="pad-list">
        <div v-for="player in players" :key="player.id" class="pad-row">
          <div class="pad-who">
            <b>{{ player.wind }}</b>
            <span>{{ player.nickname }}</span>
          </div>
          <div class="pad-controls">
            <button type="button" @click="bump(player.id, -10)">-10</button>
            <button type="button" @click="bump(player.id, -1)">-1</button>
            <input
              :value="draft[player.id]"
              inputmode="numeric"
              @input="onType(player.id, $event)"
            />
            <button type="button" @click="bump(player.id, 1)">+1</button>
            <button type="button" @click="bump(player.id, 10)">+10</button>
          </div>
        </div>
      </div>

      <div class="pad-sum" :class="{ ok: sum === 0, bad: sum !== 0 }">
        合计 {{ format(sum) }}
        <span v-if="sum !== 0">（须为 0）</span>
      </div>

      <div class="pad-actions">
        <button type="button" class="ghost" @click="autoBalance">补齐零和</button>
        <button type="button" class="ghost" @click="reset">清零</button>
        <button type="button" class="primary" :disabled="sum !== 0 || allZero || busy" @click="submit">
          {{ busy ? '提交中…' : '提交本局' }}
        </button>
      </div>
      <p v-if="error" class="error">{{ error }}</p>
    </div>
  </section>
</template>

<script setup>
import { computed, reactive, watch } from 'vue'

const props = defineProps({
  open: Boolean,
  players: { type: Array, default: () => [] },
  busy: Boolean,
  error: { type: String, default: '' },
})

const emit = defineEmits(['close', 'submit'])

const draft = reactive({})

watch(
  () => props.open,
  (open) => {
    if (!open) return
    for (const player of props.players) {
      draft[player.id] = 0
    }
  },
)

function asNumber(value) {
  const num = Number(value)
  return Number.isFinite(num) ? num : 0
}

const sum = computed(() => props.players.reduce((acc, p) => acc + asNumber(draft[p.id]), 0))
const allZero = computed(() => props.players.every((p) => asNumber(draft[p.id]) === 0))

function parse(value) {
  const cleaned = String(value).replace(/[^\d-]/g, '')
  if (cleaned === '-' || cleaned === '') return cleaned
  const num = parseInt(cleaned, 10)
  return Number.isNaN(num) ? 0 : num
}

function bump(id, delta) {
  draft[id] = asNumber(draft[id]) + delta
}

function onType(id, event) {
  const value = parse(event.target.value)
  draft[id] = value
}

function reset() {
  for (const player of props.players) draft[player.id] = 0
}

function autoBalance() {
  const zeros = props.players.filter((p) => asNumber(draft[p.id]) === 0)
  if (zeros.length !== 1) return
  const target = zeros[0]
  draft[target.id] = -sum.value
}

function format(n) {
  const value = Number(n || 0)
  if (value > 0) return `+${value}`
  return String(value)
}

function close() {
  emit('close')
}

function submit() {
  if (sum.value !== 0 || allZero.value) return
  const scores = {}
  for (const player of props.players) {
    scores[player.id] = asNumber(draft[player.id])
  }
  emit('submit', scores)
}
</script>
