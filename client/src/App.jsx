import { useEffect, useState } from 'react';
import { apiOrigin } from '../local-api.js';
import Accounts from './Accounts.jsx';
import { DepositForm, TransferForm } from './MoneyActions.jsx';
import { createAccount, deposit, readBalance, readBalances, transfer } from './api.js';
import { formatPaise, formatRupees, parseAccountId, parsePaise, saveAccountIds, savedAccountIds } from './wallet.js';

function syncSavedIds(checkedIds, accounts) {
  const remainingIds = savedAccountIds().filter((id) => !checkedIds.includes(id));
  saveAccountIds([...remainingIds, ...accounts.map((account) => account.account_id)]);
}

function refreshNotice(checkedIds, accounts) {
  return checkedIds.length > accounts.length
    ? 'Some saved accounts no longer exist on the server.'
    : 'Balances refreshed.';
}

function Balance({ account, busy, onCopy }) {
  const hasBalance = account?.balance_paise != null;

  return (
    <section className="balance-card" aria-labelledby="balance-title">
      <h2 id="balance-title">Available balance</h2>
      <p className="balance-value">{hasBalance ? formatRupees(account.balance_paise) : '—'}</p>
      <p className="balance-detail">
        {hasBalance && formatPaise(account.balance_paise)}
        {!hasBalance && (account ? 'Refresh accounts to load this balance.' : 'Create or open an account to see its balance.')}
      </p>
      {account && (
        <div className="balance-account">
          <div>
            <span className="balance-account-label">Account ID</span>
            <code>{account.account_id}</code>
          </div>
          <button type="button" className="button button-copy" disabled={busy} onClick={onCopy}>
            Copy ID
          </button>
        </div>
      )}
    </section>
  );
}

export default function App() {
  const [accounts, setAccounts] = useState(() => savedAccountIds().map((id) => ({
    account_id: id,
    balance_paise: null,
  })));
  const [selectedId, setSelectedId] = useState(null);
  const [pending, setPending] = useState('Loading accounts…');
  const [notice, setNotice] = useState(null);

  const activeAccount = accounts.find((account) => account.account_id === selectedId) ?? accounts[0];
  const activeId = activeAccount?.account_id;
  const recipients = accounts.filter((account) => account.account_id !== activeId && account.balance_paise !== null);
  const actionsDisabled = Boolean(pending) || activeAccount?.balance_paise == null;

  useEffect(() => {
    const controller = new AbortController();
    const ids = savedAccountIds();

    async function loadAccounts() {
      try {
        const balances = await readBalances(ids, controller.signal);
        if (controller.signal.aborted) return;
        syncSavedIds(ids, balances);
        setAccounts(balances);
        if (ids.length > balances.length) setNotice({ text: refreshNotice(ids, balances) });
      } catch (error) {
        if (!controller.signal.aborted) setNotice({ text: error.message, error: true });
      } finally {
        if (!controller.signal.aborted) setPending(null);
      }
    }

    loadAccounts();
    return () => controller.abort();
  }, []);

  function mergeAccounts(updates) {
    const byId = new Map(accounts.map((account) => [account.account_id, account]));
    for (const account of updates) byId.set(account.account_id, account);
    setAccounts([...byId.values()]);
  }

  function saveAndSelect(account) {
    mergeAccounts([account]);
    saveAccountIds([...savedAccountIds(), account.account_id]);
    setSelectedId(account.account_id);
  }

  async function runAction(label, action) {
    if (pending) return false;
    setPending(label);
    setNotice(null);
    try {
      setNotice({ text: await action() });
      return true;
    } catch (error) {
      setNotice({ text: error.message, error: true });
      return false;
    } finally {
      setPending(null);
    }
  }

  function selectAccount(id) {
    setSelectedId(id);
    setNotice(null);
  }

  function addAccount() {
    return runAction('Creating account…', async () => {
      saveAndSelect(await createAccount());
      return 'Account created.';
    });
  }

  function openAccount(input) {
    return runAction('Opening account…', async () => {
      saveAndSelect(await readBalance(parseAccountId(input)));
      return 'Account opened.';
    });
  }

  function refreshAccounts() {
    return runAction('Refreshing balances…', async () => {
      const ids = [...new Set([...accounts.map((account) => account.account_id), ...savedAccountIds()])];
      const balances = await readBalances(ids);
      syncSavedIds(ids, balances);
      setAccounts(balances);
      return refreshNotice(ids, balances);
    });
  }

  function addFunds(input) {
    return runAction('Depositing funds…', async () => {
      const amount = parsePaise(input);
      mergeAccounts([await deposit(activeId, amount)]);
      return `Deposited ${formatPaise(amount)}.`;
    });
  }

  function sendFunds(recipient, input) {
    return runAction('Sending transfer…', async () => {
      const amount = parsePaise(input);
      const result = await transfer(activeId, parseAccountId(recipient), amount);
      const updates = [result.from_account];
      if (accounts.some((account) => account.account_id === result.to_account.account_id)) {
        updates.push(result.to_account);
      }
      mergeAccounts(updates);
      return `Transferred ${formatPaise(amount)}.`;
    });
  }

  function copyAccountId() {
    return runAction('Copying account ID…', async () => {
      try {
        await navigator.clipboard.writeText(activeId);
      } catch {
        throw new Error('Could not copy. Select the account ID to copy it manually.');
      }
      return 'Account ID copied.';
    });
  }

  return (
    <>
      <header className="site-header">
        <div className="shell header-inner">
          <div className="wordmark"><span aria-hidden="true">₹</span> Paise Wallet</div>
          <a className="docs-link" href={`${apiOrigin}/docs`} target="_blank" rel="noreferrer">
            API docs <span aria-hidden="true">↗</span>
          </a>
        </div>
      </header>

      <main className="shell wallet-main">
        <div className="page-heading">
          <h1>Wallet overview</h1>
          <button type="button" className="button button-primary" disabled={Boolean(pending)} onClick={addAccount}>
            <span className="button-icon" aria-hidden="true">+</span> New account
          </button>
        </div>

        <div className="feedback" role="status" aria-atomic="true">
          {(pending || notice) && (
            <p className={notice?.error ? 'feedback-message feedback-error' : 'feedback-message'}>
              {pending || notice.text}
            </p>
          )}
        </div>

        <div className="wallet-layout">
          <Accounts
            accounts={accounts}
            activeId={activeId}
            busy={Boolean(pending)}
            loading={pending === 'Loading accounts…'}
            onSelect={selectAccount}
            onOpen={openAccount}
            onRefresh={refreshAccounts}
          />

          <div className="wallet-detail">
            <Balance account={activeAccount} busy={Boolean(pending)} onCopy={copyAccountId} />
            <div className="actions-grid">
              <DepositForm key={`deposit-${activeId}`} disabled={actionsDisabled} onDeposit={addFunds} />
              <TransferForm
                key={`transfer-${activeId}`}
                recipients={recipients}
                disabled={actionsDisabled}
                onTransfer={sendFunds}
              />
            </div>
          </div>
        </div>
      </main>
    </>
  );
}
