<template>
  <main class="page room-page">
    <header class="room-bar">
      <button class="text-btn" type="button" @click="goHome">离开</button>
      <div class="code-block">
        <span class="code-label">房间码</span>
        <button class="code-digits" type="button" @click="copyCode">
          <span v-for="(ch, idx) in digits" :key="idx">{{ ch }}</span>
        </button>
        <small>{{ copied ? '已复制' : '点击复制' }}</small>
      </div>
      <span class="status-pill">{{ statusText }}</span>
    </header>

    <p v-if="error" class="error banner">{{ error }}</p>
    <p v-if="joinNeeded" class="panel join-panel">
      你还没有加入这个房间
      <label class="field">
        <span>昵称</span>
        <input v-model.trim="joinName" maxlength="12" placeholder="桌上怎么称呼你" />
      </label>
      <button class="primary" type="button" :disabled="busy" @click="doJoin">加入</button>
    </p>

    <section v-else class="seats">
      <article
        v-for="seat in seats"
        :key="seat.index"
        class="seat"
        :class="{ empty: !seat.player, me: seat.player && seat.player.id === meId }"
      >
        <template v-if="seat.player">
          <div class="seat-top">
            <b>{{ seat.player.wind }}</b>
            <span class="dot" :class="{ on: seat.player.online }" />
            <em v-if="seat.player.is_host">房主</em>
          </div>
          <h3>{{ seat.player.nickname }}</h3>
          <p class="total" :class="scoreClass(seat.player.total)">
            {{ format(seat.player.total) }}
          </p>
          <small v-if="lastDelta(seat.player.id) !== null" :class="scoreClass(lastDelta(seat.player.id))">
            上局 {{ format(lastDelta(seat.player.id)) }}
          </small>
        </template>
        <template v-else>
          <b>{{ seat.wind }}</b>
          <p class="muted">空位</p>
        </template>
      </article>
    </section>

    <section v-if="room && room.status === 'waiting' && !joinNeeded" class="actions">
      <p class="muted">{{ room.players.length }}/4 人已入座，把房间码发给牌友</p>
      <button
        v-if="isHost"
        class="primary"
        type="button"
        :disabled="room.players.length < 4 || busy"
        @click="doStart"
      >
        开始对局
      </button>
      <p v-else class="hint">等待房主开始</p>
      <button v-if="isHost" class="ghost" type="button" :disabled="busy" @click="doEnd">
        解散房间
      </button>
    </section>

    <section v-if="room && room.status === 'playing'" class="actions">
      <button class="primary" type="button" @click="padOpen = true">记一局</button>
      <div class="row-btns">
        <button class="ghost" type="button" :disabled="!room.rounds.length || busy" @click="doUndo">
          撤销上一局
        </button>
        <button v-if="isHost" class="ghost danger" type="button" :disabled="busy" @click="doEnd">
          结束本局
        </button>
      </div>
    </section>

    <section v-if="room && room.status === 'ended'" class="result panel">
      <h2>结算</h2>
      <ol>
        <li v-for="(player, idx) in ranked" :key="player.id">
          <span>第{{ idx + 1 }}名 {{ player.wind }} {{ player.nickname }}</span>
          <b :class="scoreClass(player.total)">{{ format(player.total) }}</b>
        </li>
      </ol>
      <button class="primary" type="button" @click="copyResult">
        {{ copiedResult ? '已复制结算' : '复制结算文案' }}
      </button>
      <button class="ghost" type="button" @click="newTable">返回首页</button>
    </section>

    <section v-if="room && room.rounds.length" class="history">
      <h2>局史</h2>
      <ul>
        <li v-for="round in [...room.rounds].reverse()" :key="round.id">
          <header>第 {{ round.round_no }} 局</header>
          <p>
            <span v-for="player in room.players" :key="player.id">
              {{ player.nickname }}
              <i :class="scoreClass(deltaOf(round, player.id))">{{ format(deltaOf(round, player.id)) }}</i>
            </span>
          </p>
        </li>
      </ul>
    </section>

    <ScorePad
      :open="padOpen"
      :players="room?.players || []"
      :busy="busy"
      :error="padError"
      @close="padOpen = false"
      @submit="doRound"
    />
  </main>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import ScorePad from '../components/ScorePad.vue'
import { addRound, endRoom, fetchRoom, joinRoom, startRoom, undoLast } from '../api'
import { clearSession, loadSession, saveSession } from '../storage'
import { connectRoom } from '../ws'

const WINDS = ['东', '南', '西', '北']
const route = useRoute()
const router = useRouter()

const room = ref(null)
const error = ref('')
const padError = ref('')
const busy = ref(false)
const padOpen = ref(false)
const copied = ref(false)
const copiedResult = ref(false)
const joinNeeded = ref(false)
const joinName = ref('')
const meId = ref('')
const isHost = ref(false)

let disconnect = null

const code = computed(() => String(route.params.code || '').padStart(4, '0').slice(-4))
const digits = computed(() => code.value.split(''))
const statusText = computed(() => {
  const status = room.value?.status
  if (status === 'waiting') return '等待中'
  if (status === 'playing') return '进行中'
  if (status === 'ended') return '已结束'
  return '连接中'
})

const seats = computed(() =>
  WINDS.map((wind, index) => ({
    index,
    wind,
    player: room.value?.players.find((p) => p.seat === index) || null,
  })),
)

const ranked = computed(() => {
  if (!room.value) return []
  return [...room.value.players].sort((a, b) => b.total - a.total)
})

function format(n) {
  const value = Number(n || 0)
  if (value > 0) return `+${value}`
  return String(value)
}

function scoreClass(n) {
  const value = Number(n || 0)
  if (value > 0) return 'win'
  if (value < 0) return 'lose'
  return ''
}

function deltaOf(round, playerId) {
  const hit = round.scores.find((s) => s.player_id === playerId)
  return hit ? hit.delta : 0
}

function lastDelta(playerId) {
  const rounds = room.value?.rounds || []
  if (!rounds.length) return null
  return deltaOf(rounds[rounds.length - 1], playerId)
}

function applyRoom(snapshot) {
  room.value = snapshot
  error.value = ''
}

async function copyCode() {
  try {
    await navigator.clipboard.writeText(code.value)
    copied.value = true
    setTimeout(() => {
      copied.value = false
    }, 1500)
  } catch {
    error.value = '复制失败，请长按房间码'
  }
}

function resultText() {
  const lines = [`【麻将结算】房间 ${code.value}`]
  ranked.value.forEach((player, idx) => {
    lines.push(`第${idx + 1}名  ${player.wind} ${player.nickname}  ${format(player.total)}`)
  })
  lines.push(`共 ${room.value?.rounds.length || 0} 局`)
  return lines.join('\n')
}

async function copyResult() {
  try {
    await navigator.clipboard.writeText(resultText())
    copiedResult.value = true
    setTimeout(() => {
      copiedResult.value = false
    }, 1500)
  } catch {
    error.value = '复制失败'
  }
}

function goHome() {
  router.push('/')
}

function newTable() {
  clearSession()
  router.push('/')
}

function bindSocket(token) {
  if (disconnect) disconnect()
  disconnect = connectRoom(code.value, token, {
    onSnapshot: applyRoom,
    onAuthError() {
      clearSession()
      joinNeeded.value = true
    },
  })
}

async function restore() {
  const session = loadSession()
  if (session && session.room_code === code.value) {
    meId.value = session.player_id
    isHost.value = session.is_host
    try {
      const snapshot = await fetchRoom(code.value, session.token)
      applyRoom(snapshot)
      bindSocket(session.token)
      joinNeeded.value = false
      return
    } catch (err) {
      clearSession()
      error.value = err.message
    }
  }
  joinNeeded.value = true
}

async function doJoin() {
  error.value = ''
  busy.value = true
  try {
    const result = await joinRoom(code.value, joinName.value)
    saveSession({ ...result, nickname: joinName.value })
    meId.value = result.player_id
    isHost.value = result.is_host
    joinNeeded.value = false
    const snapshot = await fetchRoom(code.value, result.token)
    applyRoom(snapshot)
    bindSocket(result.token)
  } catch (err) {
    error.value = err.message
  } finally {
    busy.value = false
  }
}

async function doStart() {
  await run((token) => startRoom(code.value, token))
}

async function doUndo() {
  if (!confirm('撤销上一局分数？')) return
  await run((token) => undoLast(code.value, token))
}

async function doEnd() {
  const msg = room.value?.status === 'waiting' ? '解散这个房间？' : '结束本局并进入结算？'
  if (!confirm(msg)) return
  await run((token) => endRoom(code.value, token))
}

async function doRound(scores) {
  padError.value = ''
  busy.value = true
  try {
    const session = loadSession()
    const snapshot = await addRound(code.value, session.token, scores)
    applyRoom(snapshot)
    padOpen.value = false
  } catch (err) {
    padError.value = err.message
  } finally {
    busy.value = false
  }
}

async function run(task) {
  error.value = ''
  busy.value = true
  try {
    const session = loadSession()
    const snapshot = await task(session.token)
    applyRoom(snapshot)
  } catch (err) {
    error.value = err.message
  } finally {
    busy.value = false
  }
}

onMounted(restore)
onUnmounted(() => {
  if (disconnect) disconnect()
})
</script>
