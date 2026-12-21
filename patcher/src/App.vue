<script setup lang="ts">
import { computed, onMounted, ref, shallowRef } from 'vue'
import {
  ROM_PROFILES,
  applyDiff,
  findProfileByHash,
  sha256Hex,
  type DiffItem,
  type RomProfile,
  type RomProfileId,
} from './patcher'

const version = import.meta.env.VITE_VERSION ?? ''

const diffs = ref<Partial<Record<RomProfileId, DiffItem[]>>>({})
const diffError = ref<string | null>(null)
const loading = ref(true)
const selectedFile = ref<File | null>(null)
const selectedProfile = ref<RomProfile | null>(null)
const selectedHash = ref<string | null>(null)
const selectedBuffer = shallowRef<ArrayBuffer | null>(null)
const detecting = ref(false)
const patching = ref(false)
const patchError = ref<string | null>(null)
let detectToken = 0

const totalDiffCount = computed(() =>
  Object.values(diffs.value).reduce((total, items) => total + (items?.length ?? 0), 0),
)
const canPatch = computed(
  () =>
    !patching.value
    && !detecting.value
    && selectedFile.value !== null
    && selectedProfile.value !== null
    && selectedBuffer.value !== null,
)

onMounted(async () => {
  try {
    const base = import.meta.env.BASE_URL
    const baseUrl = base.endsWith('/') ? base : `${base}/`
    const entries = await Promise.all(
      ROM_PROFILES.map(async (profile) => {
        const res = await fetch(`${baseUrl}${profile.diffFile}`)
        if (!res.ok) throw new Error(`加载 ${profile.diffFile} 失败: ${res.status}`)
        const data = (await res.json()) as unknown
        if (!Array.isArray(data)) throw new Error(`${profile.diffFile} 格式错误：应为数组`)
        return [profile.id, data as DiffItem[]] as const
      }),
    )
    diffs.value = Object.fromEntries(entries)
  } catch (e) {
    diffError.value = e instanceof Error ? e.message : String(e)
  } finally {
    loading.value = false
  }
})

async function onFileChange(e: Event) {
  const target = e.target as HTMLInputElement
  const file = target.files?.[0] ?? null
  const token = ++detectToken
  selectedFile.value = file
  selectedProfile.value = null
  selectedHash.value = null
  selectedBuffer.value = null
  patchError.value = null
  if (!file) return

  detecting.value = true
  try {
    const buffer = await file.arrayBuffer()
    const hash = await sha256Hex(buffer)
    if (token !== detectToken) return
    selectedHash.value = hash
    const profile = findProfileByHash(hash)
    if (!profile) {
      patchError.value = `不支持的 ROM 版本（SHA-256 ${hash}）。请选择日版 Rev 0 或 Rev 1 的未修改 ROM。`
      return
    }
    const diff = diffs.value[profile.id]
    if (!diff) {
      patchError.value = `${profile.label} 补丁尚未加载`
      return
    }
    selectedProfile.value = profile
    selectedBuffer.value = buffer
  } catch (e) {
    if (token === detectToken) {
      patchError.value = e instanceof Error ? e.message : String(e)
    }
  } finally {
    if (token === detectToken) detecting.value = false
  }
}

async function runPatch() {
  if (!canPatch.value || !selectedFile.value || !selectedProfile.value || !selectedBuffer.value) {
    return
  }
  const diff = diffs.value[selectedProfile.value.id]
  if (!diff) {
    patchError.value = '对应版本的补丁数据不可用'
    return
  }

  patching.value = true
  patchError.value = null
  try {
    const patched = applyDiff(selectedBuffer.value, diff)
    const blob = new Blob([patched], { type: 'application/octet-stream' })
    const name = `${selectedFile.value.name.replace(/\.[^.]+$/, '')} (CHS).gba`
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = name
    a.click()
    URL.revokeObjectURL(url)
  } catch (e) {
    patchError.value = e instanceof Error ? e.message : String(e)
  } finally {
    patching.value = false
  }
}
</script>

<template>
  <div class="min-h-screen bg-zinc-900 text-zinc-100 flex flex-col items-center justify-center p-6">
    <div class="w-full max-w-md rounded-2xl bg-zinc-800/80 border border-zinc-700 shadow-xl p-8">
      <h1 class="text-2xl font-bold text-center mb-2 flex items-center justify-center gap-2">
        <span class="i-mdi-file-document-edit text-amber-400" />
        火影忍者 RPG · 汉化补丁
      </h1>
      <p v-if="version" class="text-zinc-500 text-xs text-center mb-1">
        版本 {{ version }}
      </p>
      <p class="text-zinc-400 text-sm text-center mb-6">
        选择原版 GBA ROM，在浏览器内打补丁并下载，不上传任何文件。
      </p>

      <!-- 加载 diff 状态 -->
      <div v-if="loading" class="flex items-center justify-center gap-2 py-6 text-zinc-400">
        <span class="i-svg-spinners-90-ring-with-bg" />
        正在加载补丁数据…
      </div>
      <div v-else-if="diffError" class="rounded-lg bg-red-500/20 border border-red-500/50 text-red-300 px-4 py-3 mb-6">
        {{ diffError }}
      </div>
      <template v-else>
        <p class="text-zinc-500 text-sm mb-4 flex items-center gap-2">
          <span class="i-mdi-check-decagram text-emerald-400" />
          已加载 {{ ROM_PROFILES.length }} 个版本，共 {{ totalDiffCount }} 处修改。
        </p>

        <!-- 选择 ROM -->
        <label class="flex flex-col gap-2 mb-4">
          <span class="text-zinc-400 text-sm">选择原版 ROM 文件（.gba）</span>
          <input
            type="file"
            accept=".gba"
            class="block w-full text-sm text-zinc-400 file:mr-4 file:py-2 file:px-4 file:rounded-lg file:border-0 file:bg-amber-500/20 file:text-amber-300 file:font-medium hover:file:bg-amber-500/30 file:cursor-pointer cursor-pointer"
            @change="onFileChange"
          >
        </label>
        <div v-if="selectedFile" class="text-zinc-400 text-sm mb-4 flex items-start gap-2">
          <span class="i-mdi-file-check text-emerald-400 mt-0.5 shrink-0" />
          <div class="min-w-0">
            <p class="break-all">{{ selectedFile.name }}</p>
            <p v-if="detecting" class="text-zinc-500 text-xs mt-1 flex items-center gap-1">
              <span class="i-svg-spinners-90-ring-with-bg" />
              正在校验 ROM…
            </p>
            <p v-else-if="selectedProfile" class="text-emerald-400 text-xs mt-1 flex items-center gap-1">
              <span class="i-mdi-shield-check" />
              {{ selectedProfile.label }} · SHA-256 匹配
            </p>
          </div>
        </div>

        <button
          type="button"
          :disabled="!canPatch"
          class="w-full py-3 px-4 rounded-lg font-medium bg-amber-500 hover:bg-amber-400 disabled:bg-zinc-600 disabled:cursor-not-allowed text-zinc-900 transition-colors flex items-center justify-center gap-2"
          @click="runPatch"
        >
          <span v-if="patching" class="i-svg-spinners-90-ring-with-bg" />
          <span v-else class="i-mdi-download" />
          {{ patching ? '正在打补丁…' : '打补丁并下载' }}
        </button>

        <p v-if="patchError" class="mt-4 rounded-lg bg-red-500/20 border border-red-500/50 text-red-300 px-4 py-3 text-sm break-all">
          {{ patchError }}
        </p>
      </template>
    </div>

    <p class="mt-6 text-zinc-500 text-xs text-center">
      本工具在本地运行，不会上传您的 ROM 文件。
    </p>
  </div>
</template>
