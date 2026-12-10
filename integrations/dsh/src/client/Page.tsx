import { useCallback, useEffect, useId, useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'
import type { InjectFace, PropsLocale, PropsRuntime } from '@deepseek-ai/dsh-client-ui-slots'
import type {} from '@deepseek-ai/dsh-client-ui-session/client'
import type {} from '@deepseek-ai/dsh-client-ui-sidebar-right/client'
import type { SessionId } from '@deepseek-ai/dsh-session/types'
import type { Group } from '../types.ts'
import { getJson, postJson, type FinancialPosition, type Interval, type OverviewData, type PendingItem, type PlanningData, type PositionData } from './api.ts'
import { Approval } from './Approval.tsx'
import type { BeancountKey } from './locales.ts'
import { Overview } from './Overview.tsx'
import { Planning, type Strategy } from './Planning.tsx'
import css from './Page.module.css'

/** What the page is handed besides the slot's own props: its session and the page-wide memory of unsent input. */
export interface PageInjected {
  sessionId: SessionId
  /** Unsent input and the chosen tab, kept outside the components so a refresh or a switch never loses them. */
  drafts: Map<string, string>
}

type Props = PropsRuntime<'sidebar.right.pane.tab'> & InjectFace<PageInjected> & PropsLocale<'beancount'>
type Tab = 'overview' | 'planning' | 'approval'

const message = (error: unknown): string => (error instanceof Error ? error.message : String(error))

/**
 * The right-dock page. It reads the session's state from the host, and looks again when the page opens, when a turn
 * ends and when the ledger or a tool group changes. Only the data is replaced, so what is being typed stays.
 */
export function Page({ useProjection, sessionId, drafts, t }: Props) {
  const tabsId = useId()
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([])
  const view = useProjection('beancount')
  const session = String(sessionId)
  const tabKey = `${session}:tab`
  const [tab, setTabState] = useState<Tab>(drafts.get(tabKey) === 'approval' ? 'approval' : drafts.get(tabKey) === 'planning' ? 'planning' : 'overview')
  const intervalKey = `${session}:interval`
  const [interval, setIntervalState] = useState<Interval>(drafts.get(intervalKey) === 'week' ? 'week' : 'month')
  const [overview, setOverview] = useState<OverviewData | null>(null)
  const [pending, setPending] = useState<PendingItem[] | null>(null)
  const [position, setPosition] = useState<FinancialPosition | null>(null)
  const [planning, setPlanning] = useState<PlanningData | null>(null)
  const [planningError, setPlanningError] = useState<string | null>(null)
  const strategyKey = `${session}:strategy`
  const budgetKey = `${session}:budget`
  const [strategy, setStrategyState] = useState<Strategy>((drafts.get(strategyKey) as Strategy | undefined) ?? 'avalanche')
  const [budget, setBudgetState] = useState(drafts.get(budgetKey) ?? '')
  const [problem, setProblem] = useState<string | null>(null)
  const [overviewError, setOverviewError] = useState<string | null>(null)
  const [pendingError, setPendingError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [nonce, setNonce] = useState(0)

  const setTab = (next: Tab) => { drafts.set(tabKey, next); setTabState(next) }
  const refresh = useCallback(() => { setNonce(value => value + 1) }, [])

  // The projection carries the turn counter; the ledger and the tool groups come back with the overview, which is
  // what the page already reads, so a mutation just asks for it again.
  const turns = view?.turns ?? 0
  useEffect(() => {
    const controller = new AbortController()
    void (async () => {
      const [overviewResult, pendingResult] = await Promise.allSettled([
        getJson<OverviewData>(`/overview?session=${encodeURIComponent(session)}&interval=${interval}`, controller.signal),
        getJson<PendingItem[]>('/pending', controller.signal),
      ])
      if (controller.signal.aborted) return
      if (overviewResult.status === 'fulfilled') { setOverview(overviewResult.value); setOverviewError(null) } else setOverviewError(message(overviewResult.reason))
      if (pendingResult.status === 'fulfilled') { setPending(pendingResult.value); setPendingError(null) } else setPendingError(message(pendingResult.reason))
    })()
    return () => { controller.abort() }
  }, [session, turns, nonce, interval])

  // The valuation is slow enough that the accounts must not wait for it: it is asked for on its own, and the chart
  // appears when it arrives. Its failure is a sentence under the heading, never a blank page.
  useEffect(() => {
    const controller = new AbortController()
    void (async () => {
      try {
        const data = await getJson<PositionData>(`/position?session=${encodeURIComponent(session)}&interval=${interval}`, controller.signal)
        if (controller.signal.aborted) return
        setPosition(data.position)
        setProblem(data.problem)
      } catch (error) {
        if (controller.signal.aborted) return
        setPosition(null)
        setProblem(message(error))
      }
    })()
    return () => { controller.abort() }
  }, [session, turns, nonce, interval])

  // Planning is only asked for while its tab is open: it runs a simulation and a forecast.
  useEffect(() => {
    if (tab !== 'planning') return
    const controller = new AbortController()
    void (async () => {
      try {
        const query = `session=${encodeURIComponent(session)}&strategy=${strategy}${budget === '' ? '' : `&budget=${encodeURIComponent(budget)}`}`
        const data = await getJson<PlanningData>(`/planning?${query}`, controller.signal)
        if (controller.signal.aborted) return
        setPlanning(data)
        setPlanningError(null)
      } catch (error) {
        if (!controller.signal.aborted) setPlanningError(message(error))
      }
    })()
    return () => { controller.abort() }
  }, [tab, session, turns, nonce, strategy, budget])

  const change = async (run: () => Promise<unknown>) => {
    setBusy(true)
    try {
      await run()
      setNonce(value => value + 1)
    } catch (error) { setOverviewError(message(error)) } finally { setBusy(false) }
  }

  const count = pending?.length ?? 0
  const tabs: Array<{ id: Tab; label: BeancountKey }> = [
    { id: 'overview', label: 'tabOverview' },
    { id: 'planning', label: 'tabPlanning' },
    { id: 'approval', label: 'tabApproval' },
  ]
  const moveTab = (index: number, event: KeyboardEvent<HTMLButtonElement>) => {
    let next: number | null = null
    if (event.key === 'ArrowRight') next = (index + 1) % tabs.length
    if (event.key === 'ArrowLeft') next = (index - 1 + tabs.length) % tabs.length
    if (event.key === 'Home') next = 0
    if (event.key === 'End') next = tabs.length - 1
    if (next === null) return
    const target = tabs[next]
    if (target === undefined) return
    event.preventDefault()
    setTab(target.id)
    tabRefs.current[next]?.focus()
  }
  return (
    <div className={css.page} data-testid="beancount-page">
      <div className={css.bar}>
        <div className={css.tabs} role="tablist" aria-label={t('tabList')}>
          {tabs.map((item, index) => <button
            key={item.id}
            ref={(node) => { tabRefs.current[index] = node }}
            id={`${tabsId}-${item.id}-tab`}
            type="button"
            role="tab"
            aria-selected={tab === item.id}
            aria-controls={`${tabsId}-${item.id}-panel`}
            tabIndex={tab === item.id ? 0 : -1}
            className={css.tab}
            onKeyDown={(event) => { moveTab(index, event) }}
            onClick={() => { setTab(item.id) }}
          >
            {t(item.label)}{item.id === 'approval' && count > 0 && <span className={css.badge}>{count}</span>}
          </button>)}
        </div>
      </div>
      {tab === 'overview' && (
        <div id={`${tabsId}-overview-panel`} role="tabpanel" aria-labelledby={`${tabsId}-overview-tab`}><Overview
          t={t}
          data={overview}
          error={overviewError}
          busy={busy}
          position={position}
          problem={problem}
          onRefresh={refresh}
          interval={interval}
          onInterval={(next) => { drafts.set(intervalKey, next); setIntervalState(next) }}
          onLedger={(next) => { void change(() => postJson('/ledger', { session, ledger: next })) }}
          onGroup={(group: Group, enabled) => { void change(() => postJson('/groups', { session, group, enabled })) }}
          onRefreshRates={() => {
            const ledger = overview?.state.ledger ?? overview?.active ?? null
            if (ledger === null) return
            void change(() => postJson('/refresh-rates', { ledger }))
          }}
        /></div>
      )}
      {tab === 'planning' && (
        <div id={`${tabsId}-planning-panel`} role="tabpanel" aria-labelledby={`${tabsId}-planning-tab`}><Planning
          t={t}
          data={planning}
          error={planningError}
          strategy={strategy}
          budget={budget}
          onChange={(nextStrategy, nextBudget) => {
            drafts.set(strategyKey, nextStrategy)
            drafts.set(budgetKey, nextBudget)
            setStrategyState(nextStrategy)
            setBudgetState(nextBudget)
          }}
        /></div>
      )}
      {tab === 'approval' && (
        <div id={`${tabsId}-approval-panel`} role="tabpanel" aria-labelledby={`${tabsId}-approval-tab`}><Approval
          t={t}
          items={pending}
          error={pendingError}
          drafts={drafts}
          sessionKey={session}
          onResolve={async (item, verb, note) => {
            await postJson('/resolve', { ledger: item.ledger, id: item.change.id, verb, note })
            refresh()
          }}
        /></div>
      )}
    </div>
  )
}

export type { BeancountKey }
