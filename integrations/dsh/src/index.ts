import { readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import type { Context } from '@deepseek-ai/cordis'
import type { Agent } from '@deepseek-ai/dsh-agent'
import type {} from '@deepseek-ai/dsh-client-connection'
import type {} from '@deepseek-ai/dsh-commands'
import { credentialRef } from '@deepseek-ai/dsh-credentials'
import type {} from '@deepseek-ai/dsh-credentials'
import type {} from '@deepseek-ai/dsh-host-webserver'
import type { Session } from '@deepseek-ai/dsh-session'
import type { SessionId } from '@deepseek-ai/dsh-session/types'
import type {} from '@deepseek-ai/dsh-session-projection'
import type {} from '@deepseek-ai/dsh-skill'
import type {} from '@deepseek-ai/dsh-storage-domain'
import type {} from '@deepseek-ai/dsh-user-questions'
import { AgentToolRegistry } from '@deepseek-ai/dsh-tools/pipeline'
import { Finance } from './finance.ts'
import { judge } from './guard.ts'
import { createRoutes, type CredentialStatus, type SessionHandle } from './routes.ts'
import { Config, settingsOf, type Accessors } from './settings.ts'
import { applyChange, defaultLedgerState, fold, initialState, isGroup, viewSchema } from './state.ts'
import { ledgerDomain } from './store.ts'
import { type CardAsk, financeTools, type GroupedTool, reviewTool } from './tools.ts'
import type { BeancountView, LedgerState, StateRecord } from './types.ts'

export { Config }

/** The Loader entry id, and the settings namespace. */
export const name = 'beancount'

export const inject = ['tools', 'sessionProjections', 'sessions', 'commands', 'storageDomain', 'agents']

const SKILL_PATH = join(dirname(fileURLToPath(import.meta.url)), '..', 'skills', 'finance', 'SKILL.md')
const USAGE = '/finance ledger <id> | tools <record|analysis> <on|off> | status'

/** The skill file's frontmatter and body; ours declares exactly `name` and `description`. */
function parseSkill(source: string): { name: string; description: string; body: string } {
  const match = /^---\r?\n([\s\S]*?)\r?\n---\r?\n([\s\S]*)$/.exec(source)
  if (match === null) return { name: 'finance', description: '', body: source.trim() }
  const fields: Record<string, string> = {}
  for (const line of (match[1] ?? '').split(/\r?\n/)) {
    const at = line.indexOf(':')
    if (at > 0) fields[line.slice(0, at).trim()] = line.slice(at + 1).trim()
  }
  return { name: fields.name ?? 'finance', description: fields.description ?? '', body: (match[2] ?? '').trim() }
}

export async function apply(ctx: Context, config: Accessors): Promise<void> {
  const settings = () => settingsOf(config)
  const ref = (which: 'token' | 'approval' = 'token') =>
    credentialRef(which === 'approval' ? settings().approvalTokenRef : settings().tokenRef)
  const token = async () => (await ctx.get('credentials')?.resolve(ref()))?.value
  // A service started with BEANCOUNT_MCP_APPROVAL_TOKEN refuses a request that speaks as the person without it, so
  // the dock's approve call needs this one too. Resolved per call, never held.
  const approval = async () => (await ctx.get('credentials')?.resolve(ref('approval')))?.value
  const finance = new Finance(settings, token, approval)

  // The ledger and the tool groups are this plugin's own data, so they live in its storage domain. Only the turn
  // counter is projected from the session log, because that is derived from events the session already has.
  const storage = ctx.get('storageDomain')
  if (storage === undefined) throw new Error('this profile has no storage domain: dsh-base provides it')
  const domain = await storage.open(ledgerDomain)
  ctx.effect(() => async () => {
    await domain.close()
  }, 'dsh-beancount: ledger domain')
  const records = domain.table('sessions')
  // Reserved row: the last ledger and groups any conversation in this profile settled on. A session id can never be
  // this, so a new conversation inherits it instead of starting over with "which ledger?".
  const LAST = 'last'

  const projection = await ctx.sessionProjections.register({
    key: 'beancount',
    stateVersion: 1,
    stateSchema: viewSchema,
    init: initialState,
    apply: fold,
    wire: { viewSchema, view: state => state },
  })

  /**
   * A session's state: its stored record, plus what the projection derives from the log. A session that has recorded
   * nothing yet inherits the last ledger used in the profile, so a new conversation does not start by asking which one.
   */
  const stateOf = (session: Session): BeancountView => ({
    ...(records.get(String(session.id)) ?? records.get(LAST) ?? defaultLedgerState()),
    turns: projection.stateOf(session).turns,
  })

  const write = async (session: Session, change: StateRecord): Promise<void> => {
    const key = String(session.id)
    const current: LedgerState = records.get(key) ?? records.get(LAST) ?? defaultLedgerState()
    const next = applyChange(current, change)
    await records.put(key, next)
    await records.put(LAST, { ledger: next.ledger, groups: { ...next.groups } })
    // The groups decide which tools this conversation's agents see, so a change reaches them now.
    for (const agent of ctx.agents.list()) if (agent.session === session) offer(agent)
  }

  // Which tools each agent sees. DSH 0.3 removed the step-time `when` condition: a provider adds the tools for an
  // agent when it knows the agent's state changed — on creation, when the conversation's groups change, and when the
  // service turns out to offer an ability it did not when the last answer was given.
  const available = new AgentToolRegistry()
  const registered = new Set<string>()
  const grouped: GroupedTool[] = []
  /** What one agent may call: registered tools, in a group it switched on, whose capability the service has. */
  function offer(agent: Agent): void {
    const state = stateOf(agent.session)
    available.set(agent, grouped
      .filter(({ group, definition, needs }) => registered.has(definition.name) && (group === 'core' || state.groups[group]) && (needs === undefined || finance.can(needs)))
      .map(({ definition }) => definition.name))
  }
  const offerAll = (): void => { for (const agent of ctx.agents.list()) offer(agent) }

  /**
   * The newest image among the user's messages in this session, read back from the attachment store. Nothing the model
   * wrote is used: only what the user sent. DSH stores the normalized image, which is what the model saw.
   */
  const attachedImage = async (agent: Agent) => {
    const attachments = ctx.get('attachments') as { readImage(ref: unknown, signal?: AbortSignal): Promise<{ ref: { mediaType: string }; data: Uint8Array }> } | undefined
    if (attachments === undefined) return undefined
    let newest: { mediaType: string } | undefined
    for (const message of (agent.session as unknown as { surface: { messages: ReadonlyMap<unknown, { role: string; content: unknown }> } }).surface.messages.values()) {
      if (message.role !== 'user' || !Array.isArray(message.content)) continue
      for (const block of message.content as { type: string; attachment?: { mediaType: string } }[]) {
        if (block.type === 'image' && block.attachment !== undefined) newest = block.attachment
      }
    }
    if (newest === undefined) return undefined
    const stored = await attachments.readImage(newest)
    const extension = stored.ref.mediaType === 'image/jpeg' ? 'jpg' : stored.ref.mediaType.replace('image/', '')
    return { name: `attached.${extension}`, type: stored.ref.mediaType, bytes: stored.data }
  }

  // Set once the profile's question service is there, so a write tool can carry the card in the same call.
  let askCard: CardAsk | undefined
  for (const { group, definition, needs } of financeTools({
    finance,
    attachedImage,
    ask: () => askCard,
    stateOf: agent => stateOf(agent.session),
    update: (agent, change) => write(agent.session, change),
  })) {
    grouped.push({ group, definition, ...(needs === undefined ? {} : { needs }) })
    ctx.effect(() => {
      registered.add(definition.name)
      const remove = available.register(definition)
      return () => { registered.delete(definition.name); remove() }
    }, `dsh-beancount: tool ${definition.name}`)
  }
  // After the loop: `include` takes a live view of the registry, and the tools it shows are registered by then.
  ctx.effect(() => ctx.tools.include(available), 'dsh-beancount: tools')

  // What this deployment actually offers: a tool whose capability is missing is not offered, so the page must not list
  // it either. The page reads this map from `/overview`, and it follows the registrations and the abilities.
  const catalogue: Record<'core' | 'record' | 'analysis', string[]> = { core: [], record: [], analysis: [] }
  const catalogueOf = (): void => {
    for (const group of ['core', 'record', 'analysis'] as const) catalogue[group].length = 0
    for (const { group, definition, needs } of grouped) {
      if (registered.has(definition.name) && (needs === undefined || finance.can(needs))) catalogue[group].push(definition.name)
    }
  }
  // Asked at load, when a new conversation starts and after a call to the service: those are the moments the answer
  // can plausibly have changed, and with nothing else retrying it a service that was still starting would stay unknown.
  const refresh = async (): Promise<void> => {
    if (!await finance.probe()) return
    offerAll()
    catalogueOf()
  }
  catalogueOf()
  offerAll()
  void refresh()
  ctx.on('agent/created', ({ agent }) => { offer(agent); void refresh() })
  ctx.on('tools/post-execute', async (exec, _result, next) => {
    if (exec.name.startsWith('finance_')) void refresh()
    return next()
  })

  // The card rides DSH's own user-question service, which every dsh-base profile mounts. Without it the tool is not
  // registered at all, and the dock page stays the only way to approve.
  ctx.inject(['userQuestions'], (scoped) => {
    askCard = request => scoped.userQuestions.ask(request)
    const definition = reviewTool({
      finance,
      stateOf: agent => stateOf(agent.session),
      ask: askCard,
    })
    if (!grouped.some(item => item.definition.name === definition.name)) grouped.push({ group: 'core', definition })
    scoped.effect(() => {
      registered.add(definition.name)
      const remove = available.register(definition)
      offerAll()
      catalogueOf()
      return () => { registered.delete(definition.name); remove(); offerAll() }
    }, 'dsh-beancount: review card')
  })

  ctx.on('tools/pre-execute', async (exec, next) => {
    const current = settings()
    if (!current.guard) return next()
    const reason = judge(exec.name, exec.arguments, { paths: current.guardPaths })
    return reason === undefined ? next() : { kind: 'deny', reason }
  })

  ctx.commands.register({
    name: 'finance',
    description: 'Choose the ledger or switch tool groups for this conversation.',
    input: { hint: 'ledger <id> | tools <record|analysis> <on|off> | status' },
    recordInput: false,
    async handler({ agent, rawInput }) {
      const [verb, first, second] = rawInput.trim().split(/\s+/)
      const state = stateOf(agent.session)
      if (verb === 'status') {
        return { kind: 'success', text: `ledger: ${state.ledger ?? 'none'}; record tools ${state.groups.record ? 'on' : 'off'}; analysis tools ${state.groups.analysis ? 'on' : 'off'}` }
      }
      if (verb === 'ledger' && first !== undefined) {
        await write(agent.session, { ledger: first })
        return { kind: 'success', text: `Working on ledger ${first}.` }
      }
      if (verb === 'tools' && first !== undefined && isGroup(first) && (second === 'on' || second === 'off')) {
        await write(agent.session, { groups: { [first]: second === 'on' } })
        return { kind: 'success', text: `${first} tools ${second}.` }
      }
      return { kind: 'error', text: `usage: ${USAGE}` }
    },
  })

  ctx.inject(['skills'], (skillCtx) => {
    let skill: ReturnType<typeof parseSkill>
    try {
      skill = parseSkill(readFileSync(SKILL_PATH, 'utf8'))
    } catch {
      return
    }
    skillCtx.effect(() => skillCtx.skills.register({ name: skill.name, description: skill.description, content: skill.body, source: 'runtime' }), 'dsh-beancount: skill')
  })

  const credential = {
    async status(which: 'token' | 'approval' = 'token'): Promise<CredentialStatus> {
      const credentials = ctx.get('credentials')
      if (credentials === undefined) return { configured: false, writable: false }
      const info = await credentials.describe(ref(which))
      return { configured: info.configured, writable: info.writable, ...(info.source === undefined ? {} : { source: info.source }) }
    },
    async set(value: string, which: 'token' | 'approval' = 'token'): Promise<void> {
      const credentials = ctx.get('credentials')
      if (credentials === undefined) throw new Error('this profile has no credential store')
      await credentials.set(ref(which), value)
    },
    async unset(which: 'token' | 'approval' = 'token'): Promise<void> {
      await ctx.get('credentials')?.unset(ref(which))
    },
  }

  const routes = createRoutes({
    finance,
    credential,
    tools: catalogue,
    session(id): SessionHandle | undefined {
      let session: Session | undefined
      try {
        session = ctx.sessions.get(id as SessionId)
      } catch {
        return undefined
      }
      if (session === undefined) return undefined
      const found = session
      return { state: () => stateOf(found), update: change => write(found, change) }
    },
  })

  ctx.inject(['connection'], (web) => {
    for (const route of routes) {
      web.effect(() => {
        const remove = web.connection.fetch.register({
          path: `/api/beancount${route.path}`,
          methods: [...route.methods],
          requestBody: 'buffered',
          fetch: request => route.handle(request),
        })
        return () => { void remove() }
      }, `dsh-beancount: route ${route.path}`)
    }
  })
}
