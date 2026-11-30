import type { ReactNode } from 'react'
import clsx from 'clsx'
import Link from '@docusaurus/Link'
import Layout from '@theme/Layout'
import useBaseUrl from '@docusaurus/useBaseUrl'
import Translate, { translate } from '@docusaurus/Translate'

import styles from './index.module.css'

function RouteNode({ children }: { children: ReactNode }) {
  return <span className={styles.routeNode}>{children}</span>
}

export default function Home(): ReactNode {
  const logo = useBaseUrl('/img/brand-mark.svg')
  const serviceLayout = translate({
    id: 'homepage.ownership.layout',
    message: `one ASGI service
|-- REST API
|-- optional MCP endpoint
|-- human review interface
\\-- Beancount engine -> ledger files`,
  })

  return (
    <Layout
      title={translate({ id: 'homepage.title', message: 'Beancount for agents' })}
      description={translate({ id: 'homepage.description', message: 'Let agents help with bookkeeping through validated operations and human-approved changes.' })}>
      <main className={clsx(styles.home, 'docs-home')}>
        <section className={styles.hero}>
          <div className={styles.heroCopy}>
            <div className={styles.heroIdentity}>
              <img src={logo} alt="" width="42" height="42" />
              <span><Translate id="homepage.identity">Beancount for agents</Translate></span>
            </div>
            <h1><Translate id="homepage.hero.line1">Useful agents.</Translate><br /><Translate id="homepage.hero.line2">Untouched ledger.</Translate></h1>
            <p>
              <Translate id="homepage.hero.body">Turn everyday financial intent into validated Beancount operations without giving an agent raw file access or the ability to approve its own work.</Translate>
            </p>
            <div className={styles.heroActions}>
              <Link id="get-started" className={styles.primaryAction} to="/getting-started/quickstart"><Translate id="homepage.hero.quickstart">Start the quickstart</Translate></Link>
              <Link className={styles.secondaryAction} to="/concepts/proposals"><Translate id="homepage.hero.proposals">Understand proposals</Translate></Link>
            </div>
          </div>

          <aside className={styles.heroAside} aria-label={translate({ id: 'homepage.principles.label', message: 'Project principles' })}>
            <p><Translate id="homepage.principles.ledger">Your ledger stays plain text.</Translate></p>
            <p><Translate id="homepage.principles.validation">Invalid changes stop before the write.</Translate></p>
            <p><Translate id="homepage.principles.decision">Agents propose. You decide.</Translate></p>
          </aside>
        </section>

        <section className={styles.receipt} aria-labelledby="receipt-title">
          <header className={styles.receiptHeader}>
            <h2 id="receipt-title"><Translate id="homepage.receipt.title">One change, shown end to end</Translate></h2>
            <span><Translate id="homepage.receipt.caption">Illustrative proposal · validated</Translate></span>
          </header>
          <div className={styles.routeLine} aria-hidden="true" />
          <div className={styles.receiptStages}>
            <article className={styles.stage}>
              <div className={styles.stageLabel}><RouteNode>1</RouteNode><Translate id="homepage.receipt.intent.label">Intent</Translate></div>
              <h3><Translate id="homepage.receipt.intent.example">{'Sample request: "I paid the pharmacy £18.65 on my card."'}</Translate></h3>
              <p><Translate id="homepage.receipt.intent.body">The agent asks for a purpose-built expense operation, not permission to edit ledger text.</Translate></p>
            </article>
            <article className={styles.stage}>
              <div className={styles.stageLabel}><RouteNode>2</RouteNode><Translate id="homepage.receipt.postings.label">Exact postings</Translate></div>
              <h3><Translate id="homepage.receipt.postings.title">What would change</Translate></h3>
              <dl className={styles.postings}>
                <div><dt>Expenses:Health:Pharmacy</dt><dd><span style={{color: 'var(--blue)', fontSize: '.6rem', textTransform: 'uppercase'}}><Translate id="homepage.receipt.sample">Sample</Translate>&nbsp;</span>18.65 GBP</dd></div>
                <div><dt>Liabilities:Card</dt><dd><span style={{color: 'var(--blue)', fontSize: '.6rem', textTransform: 'uppercase'}}><Translate id="homepage.receipt.sample">Sample</Translate>&nbsp;</span>−18.65 GBP</dd></div>
              </dl>
              <span className={styles.validated}><Translate id="homepage.receipt.validated">Parsed, booked and balanced</Translate></span>
            </article>
            <article className={clsx(styles.stage, styles.decisionStage)}>
              <div className={styles.stageLabel}><RouteNode>3</RouteNode><Translate id="homepage.receipt.decision.label">Human decision</Translate></div>
              <h3><Translate id="homepage.receipt.decision.title">Nothing writes itself.</Translate></h3>
              <p><Translate id="homepage.receipt.decision.body">Review the exact consequence. Approval is a separate door the agent cannot reach.</Translate></p>
              <div className={styles.decisionExample} aria-label={translate({ id: 'homepage.receipt.decision.controls', message: 'Illustrative decision controls' })}>
                <span><Translate id="homepage.receipt.reject">Reject</Translate></span><strong><Translate id="homepage.receipt.approve">Approve</Translate></strong>
              </div>
            </article>
          </div>
          <footer className={styles.receiptFooter}>
            <Translate id="homepage.receipt.flow">Intent / staged ledger / validation / human approval / atomic write</Translate>
          </footer>
        </section>

        <section className={styles.boundary}>
          <div className={styles.sectionHeading}>
            <h2><Translate id="homepage.boundary.title">The boundary is the product.</Translate></h2>
            <p><Translate id="homepage.boundary.body">Agents get useful financial tools. They do not get a text editor, a credential, or an approval button.</Translate></p>
          </div>
          <div className={styles.boundaryFlow}>
            <div><strong><Translate id="homepage.boundary.agent.title">Agent surfaces</Translate></strong><span><Translate id="homepage.boundary.agent.body">MCP and native tools express business intent.</Translate></span></div>
            <div><strong><Translate id="homepage.boundary.service.title">Service layer</Translate></strong><span><Translate id="homepage.boundary.service.body">Recipes compile, stage and validate operations.</Translate></span></div>
            <div><strong><Translate id="homepage.boundary.user.title">Your side</Translate></strong><span><Translate id="homepage.boundary.user.body">Exact postings are approved before an atomic write.</Translate></span></div>
          </div>
          <Link className={styles.textLink} to="/concepts/security"><Translate id="homepage.boundary.link">Read the security model</Translate></Link>
        </section>

        <section className={styles.ownership}>
          <div>
            <h2><Translate id="homepage.ownership.title">Still your books.</Translate></h2>
            <p><Translate id="homepage.ownership.body">The durable source of truth remains an ordinary Beancount ledger. Open it with Fava, edit it by hand, back it up, or move it elsewhere.</Translate></p>
          </div>
          <pre aria-label={translate({ id: 'homepage.ownership.layoutLabel', message: 'Example service layout' })}><code>{serviceLayout}</code></pre>
        </section>

        <section className={styles.paths}>
          <div className={styles.sectionHeading}>
            <h2><Translate id="homepage.paths.title">Choose the way in.</Translate></h2>
            <p><Translate id="homepage.paths.body">Run the service, connect an agent, or inspect the contracts before committing to either.</Translate></p>
          </div>
          <nav className={styles.pathLinks} aria-label={translate({ id: 'homepage.paths.label', message: 'Getting started paths' })}>
            <Link to="/getting-started/quickstart"><strong><Translate id="homepage.paths.service.title">Run the service</Translate></strong><span><Translate id="homepage.paths.service.body">Docker and source quickstart</Translate></span></Link>
            <Link to="/guides/claude-code"><strong>Claude Code</strong><span><Translate id="homepage.paths.claude.body">MCP, guard hook and review commands</Translate></span></Link>
            <Link to="/guides/deepseek-harness"><strong>DeepSeek Harness</strong><span><Translate id="homepage.paths.dsh.body">Native tools and approval dock</Translate></span></Link>
            <Link to="/reference/rest-api"><strong><Translate id="homepage.paths.api.title">Read the API</Translate></strong><span><Translate id="homepage.paths.api.body">REST and agent-facing contracts</Translate></span></Link>
          </nav>
        </section>

        <section className={styles.status}>
          <div><h2><Translate id="homepage.status.title">Young project, explicit expectations.</Translate></h2><p><Translate id="homepage.status.body">The service and integrations work and are tested, but APIs and tool names can still change. Keep a backup of your ledger, as you would for any hand-edited file.</Translate></p></div>
          <Link className={styles.primaryAction} to="/getting-started/quickstart"><Translate id="homepage.status.link">Start with a throwaway ledger</Translate></Link>
        </section>
      </main>
    </Layout>
  )
}
