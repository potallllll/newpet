'use strict';

// Standalone test runner. Never imported by the deployed application.
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const crypto = require('node:crypto');
const {spawnSync} = require('node:child_process');
const repo = path.resolve(__dirname, '..');
const fixtures = path.join(__dirname, 'm4_2_ai_local');
const reviewedOps = 'fd3a7e8f47cb6ffc66682c6a9aee1c2039fb90849efa26bbdc85d4e4eabcbd7f';
const reviewedSchemas = 'b3de050173f4bc05a37d22318d09ff551d8471f5d91024cd8ecce70d529b738c';
const ids = new Set([
  'getOwnService', 'getOwnWashAiReport', 'startOwnWashAiReport',
  'listStockIntakes', 'startStockIntake', 'getStockIntake', 'postStockIntake',
  'listStaffProducts', 'listStoreProductCategories',
]);
const reviewedSources = [
  'fixture-http.mjs', 'test-client.mjs', 'browser-entry.mjs',
  'verify-http.cjs', 'verify-browser.cjs', 'run.cjs',
  'preview/index.html', 'reviewed-v01/local-world.mjs',
];

function canon(data) {
  if (Array.isArray(data)) return data.map(canon);
  if (data && typeof data === 'object') {
    return Object.fromEntries(Object.keys(data).sort().map(k => [k, canon(data[k])]));
  }
  return data;
}
const digest = value => crypto.createHash('sha256').update(JSON.stringify(canon(value))).digest('hex');

function contractSubset() {
  const oas = JSON.parse(fs.readFileSync(path.join(repo, 'contracts', 'openapi.batch-a.json'), 'utf8'));
  const ops = {};
  for (const [uri, methods] of Object.entries(oas.paths)) {
    for (const [method, op] of Object.entries(methods)) {
      if (!ids.has(op?.operationId)) continue;
      if (Object.hasOwn(ops, op.operationId)) throw new Error('Duplicate fixture operation');
      const successes = Object.entries(op.responses).filter(([code]) => /^2\d\d$/.test(code));
      if (successes.length !== 1) throw new Error('Fixture must have one approved success response');
      const [status, response] = successes[0];
      ops[op.operationId] = {
        path: uri, method: method.toUpperCase(), status: Number(status),
        request: op.requestBody?.content?.['application/json']?.schema ?? null,
        response: response.content['application/json'].schema.properties.data,
        release: op['x-release-gate'], idem: op['x-idempotency'],
      };
    }
  }
  const schemas = {};
  function follow(value) {
    if (!value || typeof value !== 'object') return;
    const ref = typeof value.$ref === 'string' && /^#\/components\/schemas\/([A-Za-z0-9]+)$/.exec(value.$ref);
    if (ref && !Object.hasOwn(schemas, ref[1])) {
      const target = oas.components.schemas[ref[1]];
      if (!target) throw new Error('Missing reviewed fixture schema');
      schemas[ref[1]] = target;
      follow(target);
    }
    for (const v of Object.values(value)) follow(v);
  }
  follow(ops);
  if (Object.keys(ops).length !== ids.size || digest(ops) !== reviewedOps || digest(schemas) !== reviewedSchemas) {
    throw new Error('The selected frozen operations or schemas changed; review the AI fixture before updating its pins.');
  }
  return {ops, schemas};
}

async function main() {
  const args = process.argv.slice(2);
  if (args[0] !== '--local-fixture') {
    console.log('Local test harness disabled. No socket opened.');
    return;
  }
  const [, which = 'both', playwright, chrome] = args;
  if (!['http', 'browser', 'both'].includes(which) ||
      (which !== 'http' && (!playwright || !chrome || !path.isAbsolute(playwright) || !path.isAbsolute(chrome)))) {
    throw new Error('Usage: node tests/verify_m4_2_ai_local.cjs --local-fixture http|browser|both [absolute Playwright package] [absolute Chrome executable]');
  }
  const subset = contractSubset();
  const deps = path.resolve(process.env.NEWPET_FIXTURE_NODE_MODULES || path.join(repo, 'node_modules'));
  const esbuild = require(path.join(deps, 'esbuild'));
  if (esbuild.version !== '0.20.2' || require(path.join(deps, 'vue', 'package.json')).version !== '3.4.21') {
    throw new Error('Use the repository-locked esbuild/Vue toolchain.');
  }

  const parent = fs.realpathSync(os.tmpdir());
  const work = fs.mkdtempSync(path.join(parent, 'newpet-ai-contract-'));
  if (path.dirname(fs.realpathSync(work)) !== parent || !path.basename(work).startsWith('newpet-ai-contract-')) {
    throw new Error('Temporary fixture path is outside the designated directory.');
  }
  const files = [], dirs = [];
  function put(name, bytes) {
    const out = path.resolve(work, name);
    if (!out.startsWith(work + path.sep)) throw new Error('Fixture output path escaped the workspace');
    const dir = path.dirname(out);
    if (dir !== work && !fs.existsSync(dir)) {
      fs.mkdirSync(dir); // these reviewed paths are at most one directory beneath work
      dirs.push(dir);
    }
    const fd = fs.openSync(out, 'wx');
    files.push(out);
    try { fs.writeFileSync(fd, bytes); } finally { fs.closeSync(fd); }
  }

  try {
    for (const f of reviewedSources) put(f, fs.readFileSync(path.join(fixtures, f)));
    put('reviewed-v01/contract-subset.json', JSON.stringify(subset));
    const config = {bundle: true, target: 'es2022', minify: true, legalComments: 'eof', nodePaths: [deps], write: false};
    const buildTo = async (entry, out, settings) => {
      const result = await esbuild.build({...config, ...settings, entryPoints: [path.join(work, entry)]});
      if (result.outputFiles.length !== 1) throw new Error('Unexpected fixture build outputs');
      put(out, result.outputFiles[0].contents);
    };
    await buildTo('fixture-http.mjs', 'test-bin/loopback.cjs', {platform: 'node', format: 'cjs'});
    await buildTo('browser-entry.mjs', 'preview/app.js', {
      platform: 'browser', format: 'iife',
      alias: {
        'reviewed-stock': path.join(repo, 'apps/miniapp/src/workbench/pages/index/stock.ts'),
        'reviewed-stock-form': path.join(repo, 'apps/miniapp/src/workbench/pages/index/stock-form.ts'),
        'reviewed-k2': path.join(repo, 'apps/shared/k2.ts'),
      },
      define: {
        'import.meta.env.VITE_NEWPET_API_BASE': '""',
        'process.env.NODE_ENV': '"production"',
        '__VUE_OPTIONS_API__': 'true',
        '__VUE_PROD_DEVTOOLS__': 'false',
      },
    });

    console.log('PASS reviewed nine frozen operations and schema graph; local test bundle built from repository stockWork.');
    const child = spawnSync(process.execPath, [path.join(work, 'run.cjs'), ...args], {
      cwd: work, stdio: 'inherit', shell: false, windowsHide: true, timeout: 120000,
    });
    if (child.error) throw child.error;
    if (child.status !== 0) process.exitCode = child.status || 1;
  } finally {
    // Remove only the known files and directories created above, never recursively.
    for (const f of files.reverse()) fs.unlinkSync(f);
    for (const d of dirs.reverse()) fs.rmdirSync(d);
    fs.rmdirSync(work);
  }
}

main().catch(e => { console.error(e.message); process.exitCode = 1; });
