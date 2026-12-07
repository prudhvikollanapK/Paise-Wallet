import { useState } from 'react';
import { formatPaise } from './wallet.js';

export default function Accounts({ accounts, activeCode, hasSavedReferences, busy, loading, onSelect, onOpen, onRefresh }) {
  const [accountCode, setAccountCode] = useState('');
  const query = accountCode.trim().toUpperCase();
  const matches = accounts.filter((account) => account.account_code.includes(query));

  async function openAccount(event) {
    event.preventDefault();
    if (await onOpen(accountCode)) setAccountCode('');
  }

  return (
    <aside className="panel accounts-panel" aria-labelledby="accounts-title">
      <div className="panel-heading">
        <h2 id="accounts-title">Saved accounts</h2>
        <button type="button" className="text-button" disabled={busy || (!accounts.length && !hasSavedReferences)} onClick={onRefresh}>
          Refresh
        </button>
      </div>

      <form className="open-account" onSubmit={openAccount}>
        <fieldset disabled={busy}>
          <label className="field">
            <span>Find by account code</span>
            <input
              autoComplete="off"
              autoCapitalize="characters"
              spellCheck={false}
              placeholder="Enter or paste a code"
              required
              value={accountCode}
              onChange={(event) => setAccountCode(event.target.value)}
            />
          </label>
          <button type="submit" className="button button-primary">Open account</button>
        </fieldset>
      </form>

      {matches.length > 0 && (
        <ul className="account-list">
          {matches.map((account) => (
            <li key={account.account_code}>
              <button
                type="button"
                className="account-row"
                aria-pressed={activeCode === account.account_code}
                disabled={busy}
                onClick={() => onSelect(account.account_code)}
              >
                <span className="account-mark" aria-hidden="true">₹</span>
                <span className="account-info">
                  <span className="account-code">{account.account_code}</span>
                  <span className="account-amount">{formatPaise(account.balance_paise)}</span>
                </span>
                <span className="account-arrow" aria-hidden="true">›</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {loading && <p className="accounts-empty">Loading accounts…</p>}
      {!loading && !accounts.length && (
        <p className="accounts-empty">{hasSavedReferences ? 'Saved accounts are unavailable.' : 'No saved accounts yet.'}</p>
      )}
      {accounts.length > 0 && !matches.length && <p className="accounts-empty">No saved accounts match.</p>}
    </aside>
  );
}
