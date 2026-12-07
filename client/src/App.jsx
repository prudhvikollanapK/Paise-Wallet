import { useEffect, useState } from 'react';
import { apiOrigin } from '../local-api.js';
import Accounts from './Accounts.jsx';
import { DepositForm, TransferForm } from './MoneyActions.jsx';
import { createAccount, deposit, readBalance, readBalances, transfer } from './api.js';
import {
  formatPaise, formatRupees, parseAccountCode, parsePaise, saveAccountReferences, savedAccountReferences,
} from './wallet.js';

const apiDocsUrl = import.meta.env.DEV ? `${apiOrigin}/docs` : '/api/docs';

function syncSavedAccounts(checked, accounts) {
  const remaining = savedAccountReferences().filter((reference) => !checked.includes(reference));
  saveAccountReferences([...remaining, ...accounts.map((account) => account.account_code)]);
}

function uniqueAccounts(accounts) {
  return [...new Map(accounts.map((account) => [account.account_code, account])).values()];
}

function refreshNotice(checked, accounts) {
  return checked.length > accounts.length
    ? 'Some saved accounts no longer exist on the server.'
    : 'Balances refreshed.';
}

function Balance({ account, busy, onCopy }) {
  return (
    <section className="balance-card" aria-labelledby="balance-title">
      <h2 id="balance-title">Available balance</h2>
      <p className="balance-value">{account ? formatRupees(account.balance_paise) : '—'}</p>
      <p className="balance-detail">
        {account ? formatPaise(account.balance_paise) : 'Create or open an account to see its balance.'}
      </p>
      {account && (
        <div className="balance-account">
          <div>
            <span className="balance-account-label">Account code</span>
            <code>{account.account_code}</code>
          </div>
          <button type="button" className="button button-copy" disabled={busy} onClick={onCopy}>
            Copy code
          </button>
        </div>
      )}
    </section>
  );
}

export default function App() {
  const [accounts, setAccounts] = useState([]);
  const [selectedCode, setSelectedCode] = useState(null);
  const [pending, setPending] = useState('Loading accounts…');
  const [notice, setNotice] = useState(null);

  const activeAccount = accounts.find((account) => account.account_code === selectedCode) ?? accounts[0];
  const activeCode = activeAccount?.account_code;
  const recipients = accounts.filter((account) => account.account_code !== activeCode);
  const actionsDisabled = Boolean(pending) || !activeAccount;

  useEffect(() => {
    const controller = new AbortController();
    const references = savedAccountReferences();

    async function loadAccounts() {
      try {
        const balances = await readBalances(references, controller.signal);
        if (controller.signal.aborted) return;
        syncSavedAccounts(references, balances);
        setAccounts(uniqueAccounts(balances));
        if (references.length > balances.length) setNotice({ text: refreshNotice(references, balances) });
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
    setAccounts(uniqueAccounts([...accounts, ...updates]));
  }

  function saveAndSelect(account) {
    mergeAccounts([account]);
    syncSavedAccounts([account.account_id], [account]);
    setSelectedCode(account.account_code);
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

  function selectAccount(code) {
    setSelectedCode(code);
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
      saveAndSelect(await readBalance(parseAccountCode(input)));
      return 'Account opened.';
    });
  }

  function refreshAccounts() {
    return runAction('Refreshing balances…', async () => {
      const references = [...new Set([...accounts.map((account) => account.account_code), ...savedAccountReferences()])];
      const balances = await readBalances(references);
      syncSavedAccounts(references, balances);
      setAccounts(uniqueAccounts(balances));
      return refreshNotice(references, balances);
    });
  }

  function addFunds(input) {
    return runAction('Depositing funds…', async () => {
      const amount = parsePaise(input);
      mergeAccounts([await deposit(activeAccount, amount)]);
      return `Deposited ${formatPaise(amount)}.`;
    });
  }

  function sendFunds(recipientInput, input) {
    return runAction('Sending transfer…', async () => {
      const amount = parsePaise(input);
      const code = parseAccountCode(recipientInput);
      const savedRecipient = accounts.find((account) => account.account_code === code);
      const recipient = savedRecipient ?? await readBalance(code);
      const result = await transfer(activeAccount, recipient, amount);
      const updates = [result.from_account];
      if (savedRecipient) updates.push(result.to_account);
      mergeAccounts(updates);
      return `Transferred ${formatPaise(amount)}.`;
    });
  }

  function copyAccountCode() {
    return runAction('Copying account code…', async () => {
      try {
        await navigator.clipboard.writeText(activeCode);
      } catch {
        throw new Error('Could not copy. Select the account code to copy it manually.');
      }
      return 'Account code copied.';
    });
  }

  return (
    <>
      <header className="site-header">
        <div className="shell header-inner">
          <div className="wordmark"><span aria-hidden="true">₹</span> Paise Wallet</div>
          <a className="docs-link" href={apiDocsUrl} target="_blank" rel="noreferrer">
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
            activeCode={activeCode}
            hasSavedReferences={savedAccountReferences().length > 0}
            busy={Boolean(pending)}
            loading={pending === 'Loading accounts…'}
            onSelect={selectAccount}
            onOpen={openAccount}
            onRefresh={refreshAccounts}
          />

          <div className="wallet-detail">
            <Balance account={activeAccount} busy={Boolean(pending)} onCopy={copyAccountCode} />
            <div className="actions-grid">
              <DepositForm key={`deposit-${activeCode}`} disabled={actionsDisabled} onDeposit={addFunds} />
              <TransferForm
                key={`transfer-${activeCode}`}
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
