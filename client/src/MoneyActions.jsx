import { useState } from 'react';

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
          <button type="submit" className="button button-primary">Add funds</button>
        </fieldset>
      </form>
    </section>
  );
}

export function TransferForm({ recipients, disabled, onTransfer }) {
  const [recipient, setRecipient] = useState('');
  const [amount, setAmount] = useState('');

  async function submit(event) {
    event.preventDefault();
    if (await onTransfer(recipient, amount)) setAmount('');
  }

  return (
    <section className="panel action-panel" aria-labelledby="transfer-title">
      <h2 id="transfer-title"><span className="action-mark" aria-hidden="true">↗</span> Transfer</h2>
      <form onSubmit={submit}>
        <fieldset disabled={disabled}>
          <label className="field">
            <span>Recipient account code</span>
            <input
              list="transfer-recipients"
              autoComplete="off"
              autoCapitalize="characters"
              spellCheck={false}
              placeholder="Enter or paste a code"
              required
              value={recipient}
              onChange={(event) => setRecipient(event.target.value)}
            />
          </label>
          <datalist id="transfer-recipients">
            {recipients.map(({ account_code: code }) => <option key={code} value={code} />)}
          </datalist>
          <AmountField value={amount} onChange={setAmount} />
          <button type="submit" className="button button-primary">Send transfer</button>
        </fieldset>
      </form>
    </section>
  );
}
