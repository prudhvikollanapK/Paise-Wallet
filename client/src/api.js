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
  return data;
}

function post(path, body) {
  return request(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}

export function createAccount() {
  return request('/accounts', { method: 'POST' });
}

export function readBalance(accountId, signal) {
  return request(`/accounts/${encodeURIComponent(accountId)}/balance`, { signal });
}

export function deposit(accountId, amountPaise) {
  return post(`/accounts/${encodeURIComponent(accountId)}/deposit`, { amount_paise: amountPaise });
}

export function transfer(fromAccountId, toAccountId, amountPaise) {
  return post('/transfers', {
    from_account_id: fromAccountId,
    to_account_id: toAccountId,
    amount_paise: amountPaise,
  });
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
