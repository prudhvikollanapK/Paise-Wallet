import { existsSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import concurrently from 'concurrently';
import { apiHost, apiPort } from '../local-api.js';

const root = fileURLToPath(new URL('../../', import.meta.url));
const client = fileURLToPath(new URL('../', import.meta.url));
const python = process.platform === 'win32'
  ? '.\\.venv\\Scripts\\python.exe'
  : './.venv/bin/python';

if (!existsSync(resolve(root, python))) {
  console.error('Set up the Python environment in the project README before starting the app.');
  process.exit(1);
}

const { result } = concurrently([
  { command: `${python} -m uvicorn server.main:app --host ${apiHost} --port ${apiPort} --workers 1`, cwd: root, name: 'api' },
  { command: 'npm:ui', cwd: client, name: 'web' },
], {
  killOthersOn: ['success', 'failure'],
  prefix: 'name',
  prefixColors: ['cyan', 'green'],
});

try {
  await result;
} catch {
  process.exitCode = 1;
}
