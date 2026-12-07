const storageKey = 'paise-wallet.account-ids';
const accountCodePattern = /^[A-Z0-9]{8}$/i;
const legacyIdPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const integerFormat = new Intl.NumberFormat('en-IN');

export function savedAccountReferences() {
  try {
    const stored = JSON.parse(localStorage.getItem(storageKey));
    if (!Array.isArray(stored)) return [];

    const references = new Set();
    for (const value of stored) {
      if (typeof value !== 'string') continue;
      if (accountCodePattern.test(value)) references.add(value.toUpperCase());
      if (legacyIdPattern.test(value)) references.add(value.toLowerCase());
    }
    return [...references];
  } catch {
    return [];
  }
}

export function saveAccountReferences(references) {
  try {
    localStorage.setItem(storageKey, JSON.stringify([...new Set(references)]));
  } catch {
    // The current tab can still use its accounts when storage is unavailable.
  }
}

export function parseAccountCode(value) {
  const code = value.trim();
  if (!accountCodePattern.test(code)) {
    throw new Error('Enter an eight-character account code.');
  }
  return code.toUpperCase();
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

export function formatPaise(paise) {
  return `${integerFormat.format(paise)} paise`;
}

export function formatRupees(paise) {
  const amount = BigInt(paise);
  const rupees = integerFormat.format(amount / 100n);
  const fraction = String(amount % 100n).padStart(2, '0');
  return `₹${rupees}.${fraction}`;
}
