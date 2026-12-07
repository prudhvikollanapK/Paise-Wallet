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

async function post(path, body) {
  const json = JSON.stringify(body);
  const requestId = `paise-wallet.pending:${path}:${json ?? ''}`;
  const key = pendingKey(requestId);

  try {
    const result = await request(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'Idempotency-Key': key },
      body: json,
    });
    clearPendingKey(requestId, key);
    return result;
  } catch (error) {
    if ([404, 409, 422].includes(error.status)) {
      clearPendingKey(requestId, key);
      throw error;
    }
    throw new Error('Could not confirm the request. Retry with the same details.', { cause: error });
  }
}

function refreshReplayedBalance(balance) {
  // A replay describes the original write. Prefer the latest balance when available.
  return readBalance(balance.account_id).catch(() => balance);
}

async function postBalance(path, body) {
  const { data, replayed } = await post(path, body);
  return replayed ? refreshReplayedBalance(data) : data;
}

export function createAccount() {
  return postBalance('/accounts');
}

export async function readBalance(accountId, signal) {
  const { data } = await request(`/accounts/${encodeURIComponent(accountId)}/balance`, { signal });
  return data;
}

export function deposit(accountId, amountPaise) {
  return postBalance(`/accounts/${encodeURIComponent(accountId)}/deposit`, { amount_paise: amountPaise });
}

export async function transfer(fromAccountId, toAccountId, amountPaise) {
  const { data, replayed } = await post('/transfers', {
    from_account_id: fromAccountId,
    to_account_id: toAccountId,
    amount_paise: amountPaise,
  });
  if (!replayed) return data;

  const [from_account, to_account] = await Promise.all([
    refreshReplayedBalance(data.from_account),
    refreshReplayedBalance(data.to_account),
  ]);
  return { from_account, to_account };
}

export async function readBalances(accountIds, signal) {
  const balances = await Promise.all(accountIds.map(async (id) => {
    try {
      return await readBalance(id, signal);
    } catch (error) {
      if (error.status === 404) return null;
      throw error;
    }
  }));
  return balances.filter(Boolean);
}
