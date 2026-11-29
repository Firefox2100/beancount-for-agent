import { useId, useState } from 'react'
import type { PlanningData } from './api.ts'
import type { BeancountKey } from './locales.ts'
import { grouped } from './money.ts'
import css from './Page.module.css'

type T = (key: BeancountKey, values?: Record<string, string | number>) => string
export type Strategy = 'avalanche' | 'snowball' | 'minimum'

export interface PlanningProps {
  t: T
  data: PlanningData | null
  error: string | null
  strategy: Strategy
  budget: string
  onChange(strategy: Strategy, budget: string): void
}

/** The service's refusal when nothing is owed is a normal answer here, not an error. */
const quiet = (problem: string | null): boolean => problem !== null && /nothing to plan|not enough history|no loan or credit card/.test(problem)

export function Planning({ t, data, error, strategy, budget, onChange }: PlanningProps) {
  const page = useId()
  const [draft, setDraft] = useState(budget)
  const debt = data?.debt
  const plan = debt?.data ?? null
  const holdings = data?.holdings?.data ?? null
  const forecast = data?.forecast?.data ?? null
  return (
    <div className={css.group} data-testid="beancount-planning">
      {error !== null && <div className={`${css.notice} ${css.error}`} role="alert">{t('unreachable', { message: error })}</div>}

      <section className={css.sectionBlock} aria-labelledby={`${page}-debt`}>
        <h2 id={`${page}-debt`} className={css.sectionTitle}>{t('debtPlan')}</h2>
        <div className={css.inline}>
          <label className={css.inline}>{t('debtBudget')}<input className={css.select} inputMode="decimal" value={draft} onChange={(event) => { setDraft(event.target.value) }} aria-label={t('debtBudget')} size={8} /></label>
          <select className={css.select} value={strategy} aria-label={t('debtStrategy')} onChange={(event) => { onChange(event.target.value as Strategy, draft) }}>
            <option value="avalanche">{t('debtAvalanche')}</option>
            <option value="snowball">{t('debtSnowball')}</option>
            <option value="minimum">{t('debtMinimum')}</option>
          </select>
          <button type="button" className={css.button} onClick={() => { onChange(strategy, draft) }}>{t('debtCalculate')}</button>
        </div>
        {plan === null && debt?.problem != null && (quiet(debt.problem) ? <p className={css.muted}>{t('debtNone')}</p> : <p className={css.notice} role="status">{debt.problem}</p>)}
        {plan !== null && <>
          <p>{plan.debt_free === null ? t('debtNotCleared') : t('debtFreeBy', { date: plan.debt_free })} · {t('debtOwed', { amount: `${grouped(plan.total_owed)} ${plan.currency}` })}</p>
          {plan.debts.map(item => <div className={css.row} key={item.account}><span className={css.name}>{item.account.replace(/^Liabilities:/, '')}<span className={css.muted}> {item.rate}% · {item.paid_off ?? '—'}</span></span><span className={css.amount}>{grouped(item.balance)}</span></div>)}
          <p className={css.muted}>{t('debtInterest', { interest: grouped(plan.total_interest) })}{plan.interest_saved === null ? '' : ` · ${t('debtSaved', { saved: grouped(plan.interest_saved) })}`}</p>
          {plan.assumptions.map(text => <p className={css.muted} key={text}>{text}</p>)}
        </>}
      </section>

      <section className={css.sectionBlock} aria-labelledby={`${page}-holdings`}>
        <h2 id={`${page}-holdings`} className={css.sectionTitle}>{t('holdingsTitle')}</h2>
        {holdings === null || holdings.holdings.length === 0
          ? <p className={css.muted}>{data?.holdings?.problem ?? t('noHoldings')}</p>
          : <>
            {holdings.holdings.map(item => <div className={css.row} key={`${item.account}:${item.commodity}`}><span className={css.name}>{item.commodity}<span className={css.muted}> {item.units} · {item.account.replace(/^Assets:/, '')}</span></span><span className={css.amount}>{item.value === null ? t('noPrice') : `${grouped(item.value)} ${item.cost_currency}\n${item.gain === null ? '' : grouped(item.gain)}`}</span></div>)}
            {Object.entries(holdings.annual_return).map(([currency, rate]) => <p className={css.muted} key={currency}>{t('annualReturn', { currency, rate })}</p>)}
          </>}
      </section>

      <section className={css.sectionBlock} aria-labelledby={`${page}-forecast`}>
        <h2 id={`${page}-forecast`} className={css.sectionTitle}>{t('forecastTitle')}</h2>
        {forecast === null
          ? <p className={css.muted}>{data?.forecast?.problem ?? t('forecastNone')}</p>
          : <><p>{t('forecastLowest', { middle: `${grouped(forecast.lowest.middle)} ${forecast.currency}`, date: forecast.lowest.date_of_middle_low, chance: forecast.lowest.chance_below_buffer })}</p>
            <p className={css.muted}>{t('forecastMethod', { method: forecast.method, confidence: forecast.confidence })}</p></>}
      </section>
    </div>
  )
}
