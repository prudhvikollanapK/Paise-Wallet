import { useState } from 'react';
import { formatPaise, shortAccountId } from './wallet.js';

export default function Accounts({ accounts, activeId, busy, loading, onSelect, onOpen, onRefresh }) {
  const [accountId, setAccountId] = useState('');

  async function openAccount(event) {
    event.preventDefault();
    if (await onOpen(accountId)) setAccountId('');
  }

  return (
    <aside className="panel accounts-panel" aria-labelledby="accounts-title">
      <div className="panel-heading">
        <h2 id="accounts-title">Saved accounts</h2>
        <button type="button" className="text-button" disabled={busy || !accounts.length} onClick={onRefresh}>
          Refresh
        </button>
      </div>

      {accounts.length ? (
        <ul className="account-list">
          {accounts.map((account) => (
            <li key={account.account_id}>
              <button
                type="button"
                className="account-row"
                aria-pressed={activeId === account.account_id}
                disabled={busy}
                onClick={() => onSelect(account.account_id)}
              >
                <span className="account-mark" aria-hidden="true">₹</span>
                <span className="account-info">
                  <span className="account-short-id" title={account.account_id}>
                    {shortAccountId(account.account_id)}
                  </span>
                  <span className="account-amount">
                    {account.balance_paise === null ? 'Balance unavailable' : formatPaise(account.balance_paise)}
                  </span>
                </span>
                <span className="account-arrow" aria-hidden="true">›</span>
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="accounts-empty">{loading ? 'Loading accounts…' : 'No saved accounts yet.'}</p>
      )}

      <form className="open-account" onSubmit={openAccount}>
        <fieldset disabled={busy}>
          <label className="field">
            <span>Find by account ID</span>
            <input
              autoComplete="off"
              spellCheck={false}
              placeholder="Paste an account ID"
              required
              value={accountId}
              onChange={(event) => setAccountId(event.target.value)}
            />
          </label>
          <button type="submit" className="button button-secondary">Open account</button>
        </fieldset>
      </form>
    </aside>
  );
}
