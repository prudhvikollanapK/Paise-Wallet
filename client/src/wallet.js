const storageKey = 'paise-wallet.account-ids';
const accountIdPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const integerFormat = new Intl.NumberFormat('en-IN');

export function savedAccountIds() {
  try {
    const ids = JSON.parse(localStorage.getItem(storageKey));
    return Array.isArray(ids)
      ? [...new Set(ids.filter((id) => typeof id === 'string' && accountIdPattern.test(id)))]
      : [];
  } catch {
    return [];
  }
}

export function saveAccountIds(ids) {
  try {
    localStorage.setItem(storageKey, JSON.stringify([...new Set(ids)]));
  } catch {
    // The current tab can still use its accounts when storage is unavailable.
  }
}

export function parseAccountId(value) {
  const id = value.trim().toLowerCase();
  if (!accountIdPattern.test(id)) {
    throw new Error('Enter a full account ID, including the dashes.');
  }
  return id;
}

export function parsePaise(value) {
  const digits = value.trim();
  const amount = Number(digits);
  if (!/^\d+$/.test(digits) || amount <= 0) {
    throw new Error('Enter a positive whole amount in paise.');
  }
  if (!Number.isSafeInteger(amount)) {
    throw new Error(`Enter ${formatPaise(Number.MAX_SAFE_INTEGER)} or less.`);
  }
  return amount;
}

export function shortAccountId(id) {
  return `${id.slice(0, 8)}…${id.slice(-4)}`;
}

export function formatPaise(paise) {
  return `${integerFormat.format(paise)} paise`;
}

export function formatRupees(paise) {
  const amount = BigInt(paise);
  const rupees = integerFormat.format(amount / 100n);
  const fraction = String(amount % 100n).padStart(2, '0');
  return `₹${rupees}.${fraction}`;
}
