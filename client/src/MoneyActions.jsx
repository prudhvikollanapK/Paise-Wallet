import { useState } from 'react';
import { shortAccountId } from './wallet.js';

function AmountField({ value, onChange }) {
  return (
    <label className="field">
      <span>Amount in paise</span>
      <input
        inputMode="numeric"
        autoComplete="off"
        placeholder="0"
        required
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
    </label>
  );
}

export function DepositForm({ disabled, onDeposit }) {
  const [amount, setAmount] = useState('');

  async function submit(event) {
    event.preventDefault();
    if (await onDeposit(amount)) setAmount('');
  }

  return (
    <section className="panel action-panel" aria-labelledby="deposit-title">
      <h2 id="deposit-title"><span className="action-mark" aria-hidden="true">↓</span> Deposit</h2>
      <form onSubmit={submit}>
        <fieldset disabled={disabled}>
          <AmountField value={amount} onChange={setAmount} />
          <button type="submit" className="button button-secondary">Add funds</button>
        </fieldset>
      </form>
    </section>
  );
}

export function TransferForm({ recipients, disabled, onTransfer }) {
  const [recipient, setRecipient] = useState('');
  const [externalId, setExternalId] = useState('');
  const [amount, setAmount] = useState('');
  const isCustomRecipient = recipient === 'other';
  const selectedRecipient = isCustomRecipient || recipients.some(({ account_id: id }) => id === recipient)
    ? recipient
    : '';

  async function submit(event) {
    event.preventDefault();
    const accountId = isCustomRecipient ? externalId : selectedRecipient;
    if (await onTransfer(accountId, amount)) setAmount('');
  }

  return (
    <section className="panel action-panel" aria-labelledby="transfer-title">
      <h2 id="transfer-title"><span className="action-mark" aria-hidden="true">↗</span> Transfer</h2>
      <form onSubmit={submit}>
        <fieldset disabled={disabled}>
          <div className="field">
            <label htmlFor="transfer-recipient">Recipient</label>
            <select id="transfer-recipient" required value={selectedRecipient} onChange={(event) => setRecipient(event.target.value)}>
              <option value="" disabled>Select an account</option>
              {recipients.map(({ account_id: id }) => <option key={id} value={id}>{shortAccountId(id)}</option>)}
              <option value="other">Enter another account ID</option>
            </select>
          </div>
          {isCustomRecipient && (
            <label className="field">
              <span>Recipient account ID</span>
              <input
                autoComplete="off"
                spellCheck={false}
                placeholder="Paste an account ID"
                required
                value={externalId}
                onChange={(event) => setExternalId(event.target.value)}
              />
            </label>
          )}
          <AmountField value={amount} onChange={setAmount} />
          <button type="submit" className="button button-primary">Send transfer</button>
        </fieldset>
      </form>
    </section>
  );
}
