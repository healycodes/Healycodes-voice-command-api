import './style.css'

/* ------------------------------------------------------------------ types */

type Method = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'

interface Task {
  id: number
  title: string
  done: boolean
}

interface Instruction {
  endpoint: string
  method: Method
  params: Record<string, unknown>
}

interface FlowResponse {
  transcription: string
  instruction: Instruction
  result: unknown
}

interface HistoryEntry {
  id: number
  at: string
  source: 'voice' | 'typed'
  transcription: string
  instruction: Instruction | null
  result: unknown
  outcome: string
  error: string | null
}

type Phase = 'idle' | 'recording' | 'processing'

/* ------------------------------------------------------------------ config */

// Empty = same address as the page (./start.sh serves both; `npm run dev` proxies).
const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').trim().replace(/\/+$/, '')
const MAX_RECORDING_MS = 20_000
const MIN_RECORDING_MS = 700
const RECORDING_TIMESLICE_MS = 250
const REQUEST_TIMEOUT_MS = 45_000
const STORE = {
  lang: 'voice-command-api.transcribe-language',
  history: 'voice-command-api.history',
  tasks: 'voice-command-api.tasks-copy',
}
const TIPS = ['Add buy groceries to my list', 'Mark buy groceries as done', 'Delete the first task', 'What is on my list?']

const supportsAudio = Boolean(navigator.mediaDevices?.getUserMedia) && typeof MediaRecorder !== 'undefined'

/* ------------------------------------------------------------------ state */

const state = {
  phase: 'idle' as Phase,
  elapsedMs: 0,
  level: 0,
  tasks: loadJson<Task[]>(STORE.tasks, []),
  serverUp: null as boolean | null,
  history: loadJson<HistoryEntry[]>(STORE.history, []),
  last: null as HistoryEntry | null,
  notice: null as string | null,
  highlightId: null as number | null,
}

/* ------------------------------------------------------------------ layout */

const app = mustQuery<HTMLDivElement>('#app')
app.innerHTML = `
  <header class="topbar">
    <div class="brand">
      <span class="brand-mark" aria-hidden="true"></span>
      <h1>Voice Tasks</h1>
    </div>
    <span id="server-pill" class="pill">Connecting…</span>
  </header>

  <main class="layout">
    <section class="card talk" aria-labelledby="talk-title">
      <h2 id="talk-title" class="sr-only">Talk to your list</h2>

      <div class="mic-stage">
        <svg class="ring" viewBox="0 0 220 220" aria-hidden="true">
          <circle class="ring-track" cx="110" cy="110" r="100" />
          <circle id="ring-progress" class="ring-progress" cx="110" cy="110" r="100" />
        </svg>
        <div id="level" class="level" aria-hidden="true"></div>
        <button id="mic" class="mic" type="button">
          <span id="mic-icon" class="mic-icon" aria-hidden="true"></span>
          <span id="mic-label" class="mic-label">Tap to talk</span>
        </button>
      </div>
      <p id="under-mic" class="under-mic" aria-live="polite"></p>

      <div id="result" class="result" aria-live="polite"></div>

      <form id="typed-form" class="typed">
        <label for="typed" class="sr-only">Type a command instead</label>
        <input id="typed" type="text" autocomplete="off" placeholder="…or type a command and press Enter" />
        <button class="btn ghost" type="submit">Send</button>
      </form>

      <label class="lang">
        Language I speak
        <select id="lang">
          <option value="en">English</option>
          <option value="es">Español</option>
          <option value="fr">Français</option>
          <option value="pt">Português</option>
          <option value="de">Deutsch</option>
          <option value="it">Italiano</option>
          <option value="">Detect automatically</option>
        </select>
      </label>
    </section>

    <section class="card list" aria-labelledby="list-title">
      <div class="list-head">
        <h2 id="list-title">My list</h2>
        <span id="count" class="count"></span>
      </div>
      <p id="offline-note" class="offline-note" hidden></p>
      <ul id="task-list" class="task-list"></ul>
      <form id="add-form" class="add">
        <label for="add-title" class="sr-only">New task</label>
        <input id="add-title" type="text" autocomplete="off" placeholder="Add a task" />
        <button class="btn" type="submit">Add</button>
      </form>

      <details id="history" class="history">
        <summary id="history-summary">Recent commands</summary>
        <ol id="history-list" class="history-list"></ol>
        <button id="clear-history" class="link" type="button">Clear history</button>
      </details>
    </section>
  </main>
`

const el = {
  pill: mustQuery<HTMLSpanElement>('#server-pill'),
  mic: mustQuery<HTMLButtonElement>('#mic'),
  micIcon: mustQuery<HTMLSpanElement>('#mic-icon'),
  micLabel: mustQuery<HTMLSpanElement>('#mic-label'),
  ring: mustQuery<SVGCircleElement>('#ring-progress'),
  level: mustQuery<HTMLDivElement>('#level'),
  underMic: mustQuery<HTMLParagraphElement>('#under-mic'),
  result: mustQuery<HTMLDivElement>('#result'),
  typedForm: mustQuery<HTMLFormElement>('#typed-form'),
  typed: mustQuery<HTMLInputElement>('#typed'),
  lang: mustQuery<HTMLSelectElement>('#lang'),
  count: mustQuery<HTMLSpanElement>('#count'),
  offline: mustQuery<HTMLParagraphElement>('#offline-note'),
  taskList: mustQuery<HTMLUListElement>('#task-list'),
  addForm: mustQuery<HTMLFormElement>('#add-form'),
  addTitle: mustQuery<HTMLInputElement>('#add-title'),
  historySummary: mustQuery<HTMLElement>('#history-summary'),
  historyList: mustQuery<HTMLOListElement>('#history-list'),
  clearHistory: mustQuery<HTMLButtonElement>('#clear-history'),
}

const RING_LENGTH = 2 * Math.PI * 100
el.ring.style.strokeDasharray = `${RING_LENGTH}`

/* ------------------------------------------------------------------ events */

el.lang.value = localStorage.getItem(STORE.lang) ?? 'en'
el.lang.addEventListener('change', () => localStorage.setItem(STORE.lang, el.lang.value))

el.mic.addEventListener('click', () => toggleRecording())

document.addEventListener('keydown', (event) => {
  const target = event.target as HTMLElement
  const typing = ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)
  if (event.code === 'Space' && !typing && !event.repeat) {
    event.preventDefault()
    toggleRecording()
  }
})

el.typedForm.addEventListener('submit', (event) => {
  event.preventDefault()
  const text = el.typed.value.trim()
  if (!text || state.phase !== 'idle') return
  el.typed.value = ''
  void runFlow('typed', jsonInit('POST', { transcription: text }), text)
})

el.addForm.addEventListener('submit', (event) => {
  event.preventDefault()
  const title = el.addTitle.value.trim()
  if (!title) return
  el.addTitle.value = ''
  void listAction(() => api('/tasks', jsonInit('POST', { title })))
})

el.taskList.addEventListener('click', (event) => {
  const button = (event.target as HTMLElement).closest<HTMLButtonElement>('button[data-id]')
  if (!button) return
  const id = Number(button.dataset.id)
  if (button.dataset.action === 'toggle') {
    const task = state.tasks.find((t) => t.id === id)
    if (!task) return
    task.done = !task.done // feels instant; the server confirms right after
    renderList()
    void listAction(() => api(`/tasks/${id}`, jsonInit('PATCH', { done: task.done })))
  } else if (button.dataset.action === 'delete') {
    void listAction(() => api(`/tasks/${id}`, { method: 'DELETE' }))
  }
})

el.clearHistory.addEventListener('click', () => {
  state.history = []
  saveJson(STORE.history, state.history)
  renderHistory()
})

render()
void loadTasks()
window.setInterval(() => state.phase === 'idle' && void loadTasks(), 15_000)

/* ------------------------------------------------------------------ recording */

let recorder: MediaRecorder | null = null
let chunks: BlobPart[] = []
let stream: MediaStream | null = null
let startedAt = 0
let frame = 0
let audioCtx: AudioContext | null = null
let analyser: AnalyserNode | null = null

function toggleRecording(): void {
  if (state.phase === 'processing') return
  if (state.phase === 'recording') stopRecording()
  else void startRecording()
}

async function startRecording(): Promise<void> {
  state.notice = null
  if (!supportsAudio) {
    state.notice = "This browser can't record audio. Type your command in the box below instead."
    render()
    return
  }
  try {
    chunks = []
    stream = await navigator.mediaDevices.getUserMedia({ audio: true })
    const mimeType = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus'].find((t) =>
      MediaRecorder.isTypeSupported(t),
    )
    recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream)
    recorder.ondataavailable = (e) => e.data.size > 0 && chunks.push(e.data)
    recorder.onstop = () => void finishRecording()
    recorder.start(RECORDING_TIMESLICE_MS)
    startLevelMeter(stream)
    startedAt = performance.now()
    state.phase = 'recording'
    state.last = null
    tick()
    render()
  } catch (error) {
    cleanup()
    const name = error instanceof DOMException ? error.name : ''
    state.notice =
      name === 'NotAllowedError'
        ? 'The microphone is blocked. Click the padlock (or camera icon) in the address bar, allow the microphone, then reload the page.'
        : name === 'NotFoundError'
          ? 'No microphone was found. Plug one in or type your command below.'
          : 'The microphone could not start. Close other apps using it and try again.'
    render()
  }
}

function stopRecording(): void {
  if (recorder && recorder.state === 'recording') {
    recorder.requestData()
    recorder.stop()
  }
}

function tick(): void {
  if (state.phase !== 'recording') return
  state.elapsedMs = performance.now() - startedAt
  if (analyser) {
    const data = new Uint8Array(analyser.fftSize)
    analyser.getByteTimeDomainData(data)
    let peak = 0
    for (const v of data) peak = Math.max(peak, Math.abs(v - 128))
    state.level = Math.min(1, peak / 64)
  }
  if (state.elapsedMs >= MAX_RECORDING_MS) stopRecording()
  renderMic()
  frame = requestAnimationFrame(tick)
}

function startLevelMeter(source: MediaStream): void {
  try {
    audioCtx = new AudioContext()
    analyser = audioCtx.createAnalyser()
    analyser.fftSize = 512
    audioCtx.createMediaStreamSource(source).connect(analyser)
  } catch {
    analyser = null
  }
}

async function finishRecording(): Promise<void> {
  const type = recorder?.mimeType || 'audio/webm'
  const blob = new Blob(chunks, { type })
  const duration = state.elapsedMs
  cleanup()
  if (!blob.size || duration < MIN_RECORDING_MS) {
    state.phase = 'idle'
    state.elapsedMs = 0
    state.notice = 'That was too quick. Tap, say the whole command, then tap again.'
    render()
    return
  }
  const form = new FormData()
  form.append('file', blob, type.includes('mp4') ? 'command.m4a' : type.includes('ogg') ? 'command.ogg' : 'command.webm')
  if (el.lang.value) form.append('language', el.lang.value)
  await runFlow('voice', { method: 'POST', body: form })
}

function cleanup(): void {
  cancelAnimationFrame(frame)
  stream?.getTracks().forEach((t) => t.stop())
  void audioCtx?.close().catch(() => undefined)
  stream = null
  recorder = null
  audioCtx = null
  analyser = null
  chunks = []
  state.level = 0
}

/* ------------------------------------------------------------------ backend flow */

async function runFlow(source: HistoryEntry['source'], init: RequestInit, typedText = ''): Promise<void> {
  state.phase = 'processing'
  state.notice = null
  render()

  const entry: HistoryEntry = {
    id: Date.now(),
    at: new Date().toISOString(),
    source,
    transcription: typedText,
    instruction: null,
    result: null,
    outcome: '',
    error: null,
  }

  try {
    const data = (await api('/transcribe', init)) as FlowResponse
    entry.transcription = data.transcription
    entry.instruction = { ...data.instruction, method: data.instruction.method.toUpperCase() as Method }
    entry.result = data.result
    entry.outcome = describe(entry)
    const r = data.result as Partial<Task> | null
    state.highlightId = r && typeof r === 'object' && typeof r.id === 'number' ? r.id : null
  } catch (error) {
    entry.error = toErrorMessage(error)
  }

  state.last = entry
  state.history = [entry, ...state.history].slice(0, 30)
  saveJson(STORE.history, state.history)
  state.phase = 'idle'
  state.elapsedMs = 0
  await loadTasks()
  window.setTimeout(() => {
    state.highlightId = null
    renderList()
  }, 3000)
}

function describe(entry: HistoryEntry): string {
  const i = entry.instruction
  const r = entry.result as Partial<Task> | Task[] | null
  if (!i) return 'Done.'
  if (i.method === 'GET') {
    const n = Array.isArray(r) ? r.length : state.tasks.length
    return n ? `Your list has ${n} task${n === 1 ? '' : 's'} (shown on the right).` : 'Your list is empty.'
  }
  if (i.method === 'POST' && r && !Array.isArray(r)) return `Added “${r.title}”.`
  if (i.method === 'DELETE') {
    const id = i.params.task_id
    const gone = state.tasks.find((t) => t.id === id)
    return gone ? `Deleted “${gone.title}”.` : 'Task deleted.'
  }
  if ((i.method === 'PATCH' || i.method === 'PUT') && r && !Array.isArray(r)) {
    if ('done' in i.params && i.params.done !== undefined) return r.done ? `Marked “${r.title}” as done.` : `“${r.title}” is back to do.`
    return `Renamed to “${r.title}”.`
  }
  return 'Done.'
}

/* ------------------------------------------------------------------ list */

async function loadTasks(): Promise<void> {
  try {
    state.tasks = (await api('/tasks', { method: 'GET' })) as Task[]
    saveJson(STORE.tasks, state.tasks)
  } catch {
    /* serverUp is updated by api(); keep showing the saved copy */
  }
  render()
}

async function listAction(call: () => Promise<unknown>): Promise<void> {
  try {
    await call()
    state.notice = null
  } catch (error) {
    state.notice = toErrorMessage(error)
  }
  await loadTasks()
}

/* ------------------------------------------------------------------ http */

async function api(path: string, init: RequestInit): Promise<unknown> {
  const controller = new AbortController()
  const timer = window.setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS)
  let response: Response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, { ...init, signal: controller.signal })
  } catch (error) {
    state.serverUp = false
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw new Error('The server took too long to answer. Try again in a moment.')
    }
    throw new Error("Can't reach the server. Check that ./start.sh is still running in the terminal.")
  } finally {
    window.clearTimeout(timer)
  }
  state.serverUp = true
  const text = await response.text()
  let data: unknown = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = null
  }
  if (!response.ok) {
    const detail = data && typeof data === 'object' && 'detail' in data ? (data as { detail: unknown }).detail : null
    if (typeof detail === 'string') throw new Error(detail)
    if (response.status === 404 && path === '/transcribe') throw new Error("This page isn't connected to the Voice Tasks server.")
    throw new Error(`Something went wrong on the server (error ${response.status}). Try again.`)
  }
  return data
}

function jsonInit(method: Method, body: unknown): RequestInit {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
}

/* ------------------------------------------------------------------ render */

function render(): void {
  renderMic()
  renderResult()
  renderList()
  renderHistory()
  el.pill.textContent = state.serverUp === null ? 'Connecting…' : state.serverUp ? 'Ready' : 'Server not running'
  el.pill.dataset.state = state.serverUp === null ? 'pending' : state.serverUp ? 'ok' : 'down'
}

function renderMic(): void {
  const { phase } = state
  app.dataset.phase = phase
  el.mic.disabled = phase === 'processing'
  el.mic.setAttribute('aria-pressed', String(phase === 'recording'))
  el.micLabel.textContent = phase === 'recording' ? 'Tap to stop' : phase === 'processing' ? 'Working…' : 'Tap to talk'
  el.micIcon.dataset.icon = phase === 'recording' ? 'stop' : phase === 'processing' ? 'spin' : 'mic'
  const progress = phase === 'recording' ? Math.min(1, state.elapsedMs / MAX_RECORDING_MS) : 0
  el.ring.style.strokeDashoffset = `${RING_LENGTH * (1 - progress)}`
  el.level.style.transform = `scale(${1 + state.level * 0.35})`
  el.level.style.opacity = phase === 'recording' ? `${0.25 + state.level * 0.6}` : '0'
  const left = Math.max(0, Math.ceil((MAX_RECORDING_MS - state.elapsedMs) / 1000))
  el.underMic.textContent =
    phase === 'recording'
      ? `Listening… ${left}s left`
      : phase === 'processing'
        ? 'Understanding your command…'
        : 'or press Space'
  el.underMic.dataset.warn = String(phase === 'recording' && left <= 5)
  el.typed.disabled = phase !== 'idle'
}

function renderResult(): void {
  const last = state.last
  if (state.phase === 'recording') {
    el.result.dataset.kind = 'listening'
    el.result.innerHTML = '<p class="result-big">Say your command now…</p>'
    return
  }
  if (state.notice) {
    el.result.dataset.kind = 'error'
    el.result.innerHTML = `<p class="result-label">Heads up</p><p class="result-big">${escapeHtml(state.notice)}</p>`
    return
  }
  if (!last) {
    el.result.dataset.kind = 'tips'
    el.result.innerHTML = `
      <p class="result-label">Try saying</p>
      <ul class="tips">${TIPS.map((t) => `<li>“${escapeHtml(t)}”</li>`).join('')}</ul>`
    return
  }
  const heard = last.transcription
    ? `<p class="result-label">You said</p><p class="heard">“${escapeHtml(last.transcription)}”</p>`
    : ''
  if (last.error) {
    el.result.dataset.kind = 'error'
    el.result.innerHTML = `${heard}<p class="result-big">✕ ${escapeHtml(last.error)}</p>`
    return
  }
  const i = last.instruction
  el.result.dataset.kind = 'ok'
  el.result.innerHTML = `${heard}
    <p class="result-big">✓ ${escapeHtml(last.outcome)}</p>
    ${i ? `<p class="route"><span class="method m-${i.method.toLowerCase()}">${i.method}</span> ${escapeHtml(i.endpoint)} ${escapeHtml(JSON.stringify(i.params))}</p>` : ''}`
}

function renderList(): void {
  const open = state.tasks.filter((t) => !t.done)
  const done = state.tasks.filter((t) => t.done)
  el.count.textContent = state.tasks.length ? `${open.length} left · ${done.length} done` : ''
  el.offline.hidden = state.serverUp !== false
  el.offline.textContent = state.tasks.length
    ? 'The server is not running, so this is your last saved copy. Start it with ./start.sh.'
    : 'The server is not running. Start it with ./start.sh.'

  const row = (t: Task) => `
    <li class="task ${t.done ? 'is-done' : ''} ${state.highlightId === t.id ? 'is-new' : ''}">
      <button type="button" class="check" data-action="toggle" data-id="${t.id}" role="checkbox" aria-checked="${t.done}"
        aria-label="${escapeHtml(t.title)}"><span aria-hidden="true">${t.done ? '✓' : ''}</span></button>
      <span class="task-title">${escapeHtml(t.title)}</span>
      <span class="task-id" title="Task number, useful for voice commands">#${t.id}</span>
      <button type="button" class="del" data-action="delete" data-id="${t.id}" aria-label="Delete ${escapeHtml(t.title)}">✕</button>
    </li>`
  el.taskList.innerHTML = state.tasks.length
    ? [...open, ...done].map(row).join('')
    : '<li class="empty">Nothing here yet.<br />Tap the button and say “Add buy groceries to my list”.</li>'
}

function renderHistory(): void {
  el.historySummary.textContent = `Recent commands (${state.history.length})`
  el.clearHistory.hidden = state.history.length === 0
  el.historyList.innerHTML = state.history.length
    ? state.history
        .map((h) => {
          const time = new Date(h.at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
          return `
        <li class="hist ${h.error ? 'is-error' : ''}">
          <span class="hist-time">${time} · ${h.source === 'voice' ? 'voice' : 'typed'}</span>
          <span class="hist-text">${h.transcription ? `“${escapeHtml(h.transcription)}”` : '(nothing heard)'}</span>
          <span class="hist-outcome">${escapeHtml(h.error ?? h.outcome)}</span>
        </li>`
        })
        .join('')
    : '<li class="empty small">Your commands will show up here.</li>'
}

/* ------------------------------------------------------------------ helpers */

function loadJson<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key)
    return raw ? (JSON.parse(raw) as T) : fallback
  } catch {
    return fallback
  }
}

function saveJson(key: string, value: unknown): void {
  try {
    localStorage.setItem(key, JSON.stringify(value))
  } catch {
    /* storage blocked: the app still works */
  }
}

function toErrorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'Something unexpected happened. Try again.'
}

function escapeHtml(value: string): string {
  return value
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;')
}

function mustQuery<T extends Element>(selector: string): T {
  const node = document.querySelector<T>(selector)
  if (!node) throw new Error(`Missing element: ${selector}`)
  return node
}
