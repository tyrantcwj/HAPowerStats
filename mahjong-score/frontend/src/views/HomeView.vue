<template>
  <main class="page">
    <header class="hero">
      <div class="tile-mark" aria-hidden="true">中</div>
      <h1>麻将记分</h1>
      <p>房间码进房 · 手动记分 · 实时同步</p>
    </header>

    <form class="panel" @submit.prevent="submit">
      <label class="field">
        <span>昵称</span>
        <input
          v-model.trim="nickname"
          maxlength="12"
          placeholder="桌上怎么称呼你"
          autocomplete="nickname"
        />
      </label>

      <div class="tabs">
        <button type="button" :class="{ on: mode === 'create' }" @click="mode = 'create'">
          创建房间
        </button>
        <button type="button" :class="{ on: mode === 'join' }" @click="mode = 'join'">
          加入房间
        </button>
      </div>

      <label v-if="mode === 'join'" class="field">
        <span>房间码</span>
        <input
          v-model="code"
          inputmode="numeric"
          maxlength="4"
          placeholder="4 位数字"
          class="code-input"
        />
      </label>

      <p v-if="error" class="error">{{ error }}</p>
      <p v-if="resumeHint" class="hint">
        检测到未结束的房间
        <button type="button" class="link" @click="resume">继续进入</button>
        <button type="button" class="link" @click="discard">换桌</button>
      </p>

      <button class="primary" type="submit" :disabled="busy">
        {{ busy ? '请稍候…' : mode === 'create' ? '创建并进入' : '加入房间' }}
      </button>
    </form>
  </main>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { createRoom, fetchRoom, joinRoom } from '../api'
import { clearSession, loadSession, saveSession } from '../storage'

const router = useRouter()
const route = useRoute()
const nickname = ref('')
const code = ref('')
const mode = ref('create')
const error = ref('')
const busy = ref(false)
const resumeHint = ref(false)
const existing = ref(null)

onMounted(async () => {
  const preset = String(route.query.code || '').replace(/\D/g, '').slice(0, 4)
  if (preset) {
    code.value = preset
    mode.value = 'join'
  }
  const session = loadSession()
  if (!session) return
  existing.value = session
  try {
    await fetchRoom(session.room_code, session.token)
    resumeHint.value = true
    nickname.value = nickname.value || session.nickname || ''
  } catch {
    clearSession()
    existing.value = null
  }
})

function goRoom(session) {
  saveSession(session)
  router.push(`/room/${session.room_code}`)
}

async function resume() {
  if (existing.value) goRoom(existing.value)
}

function discard() {
  clearSession()
  resumeHint.value = false
  existing.value = null
}

async function submit() {
  error.value = ''
  if (!nickname.value) {
    error.value = '请填写昵称'
    return
  }
  busy.value = true
  try {
    if (mode.value === 'create') {
      const result = await createRoom(nickname.value)
      goRoom({ ...result, nickname: nickname.value })
      return
    }
    const roomCode = code.value.replace(/\D/g, '')
    if (roomCode.length !== 4) {
      error.value = '请输入 4 位房间码'
      return
    }
    const result = await joinRoom(roomCode, nickname.value)
    goRoom({ ...result, nickname: nickname.value })
  } catch (err) {
    error.value = err.message || '操作失败'
  } finally {
    busy.value = false
  }
}
</script>
