const pendingKeys = new Map();

function pendingKey(requestId) {
  if (pendingKeys.has(requestId)) return pendingKeys.get(requestId);

  let key = crypto.randomUUID();
  try {
    key = sessionStorage.getItem(requestId) || key;
    sessionStorage.setItem(requestId, key);
  } catch {
    // Keep the key in memory when browser storage is unavailable.
  }
  pendingKeys.set(requestId, key);
  return key;
}

function clearPendingKey(requestId, key) {
  if (pendingKeys.get(requestId) !== key) return;
  pendingKeys.delete(requestId);
  try {
    sessionStorage.removeItem(requestId);
  } catch {
    // The in-memory key has already been cleared.
  }
}

async function request(path, options = {}) {
  let response;
  try {
    response = await fetch(`/api${path}`, { cache: 'no-store', ...options });
  } catch (error) {
    if (options.signal?.aborted) throw error;
    throw new Error('Could not reach the wallet API. Check that the server is running.');
  }

  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const message = typeof data?.detail === 'string'
      ? data.detail
      : 'The wallet API could not complete the request. Check that the server is running.';
    const error = new Error(message);
    error.status = response.status;
    throw error;
  }
  if (!data) throw new Error('The wallet API returned an unexpected response.');
  return { data, replayed: response.headers.get('Idempotency-Replayed') === 'true' };
}

async function post(path, body, { retryPath = path, retryBody = body, resolveResult = accountResult } = {}) {
  // Keep existing pending retries associated with the account's permanent identity.
  const requestId = `paise-wallet.pending:${retryPath}:${JSON.stringify(retryBody) ?? ''}`;
  const key = pendingKey(requestId);
  let response;

  try {
    response = await request(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'Idempotency-Key': key },
      body: JSON.stringify(body),
    });
    const result = await resolveResult(response.data, response.replayed);
    clearPendingKey(requestId, key);
    return result;
  } catch (error) {
    if (!response && [404, 409, 422].includes(error.status)) {
      clearPendingKey(requestId, key);
      throw error;
    }
    throw new Error('Could not confirm the request. Retry with the same details.', { cause: error });
  }
}

async function refreshReplayedBalance(balance) {
  // A replay describes the original write. Prefer the latest balance when available.
  try {
    return await readBalance(balance.account_code ?? balance.account_id);
  } catch (error) {
    if (!balance.account_code) throw error;
    return balance;
  }
}

function accountResult(balance, replayed) {
  return replayed || !balance.account_code ? refreshReplayedBalance(balance) : balance;
}

export function createAccount() {
  return post('/accounts');
}

export async function readBalance(reference, signal) {
  const { data } = await request(`/accounts/${encodeURIComponent(reference)}/balance`, { signal });
  if (!data.account_code) throw new Error('Restart FastAPI to load account codes.');
  return data;
}

export function deposit(account, amountPaise) {
  return post(`/accounts/${account.account_code}/deposit`, { amount_paise: amountPaise }, {
    retryPath: `/accounts/${account.account_id}/deposit`,
  });
}

async function transferResult(data, replayed) {
  if (!replayed) return data;
  const [from_account, to_account] = await Promise.all([
    refreshReplayedBalance(data.from_account),
    refreshReplayedBalance(data.to_account),
  ]);
  return { from_account, to_account };
}

export function transfer(sender, recipient, amountPaise) {
  return post('/transfers', {
    from_account_id: sender.account_code,
    to_account_id: recipient.account_code,
    amount_paise: amountPaise,
  }, {
    retryBody: {
      from_account_id: sender.account_id,
      to_account_id: recipient.account_id,
      amount_paise: amountPaise,
    },
    resolveResult: transferResult,
  });
}

export async function readBalances(references, signal) {
  const balances = await Promise.all(references.map(async (reference) => {
    try {
      return await readBalance(reference, signal);
    } catch (error) {
      if (error.status === 404) return null;
      throw error;
    }
  }));
  return balances.filter(Boolean);
}
