import { createHash } from 'node:crypto'
import { readFileSync, writeFileSync } from 'node:fs'
import { isAbsolute, relative, resolve } from 'node:path'

// The native IDE reads project.config.json. Keep environment-specific overrides out of source manifests.
/** @returns {import('vite').Plugin} */
export function compiledAppIdentity() {
  const test = process.env.NEWPET_TEST_APPID
  const official = process.env.NEWPET_BUILD_APPID
  if (test && official || ['NEWPET_TEST_CUSTOMER_APPID','NEWPET_TEST_STAFF_APPID'].some(k => process.env[k]))
    throw new Error('Conflicting WeChat build identities.')
  const id = official || test
  if (id && !/^wx[0-9a-f]{16}$/.test(id)) throw new Error('Invalid integration AppID.')
  return {
    name: 'newpet-integration-appid',
    enforce: 'post',
    closeBundle() {
      if (!id) return
      const file = resolve(process.env.UNI_OUTPUT_DIR || 'dist/build/mp-weixin', 'project.config.json')
      const project = JSON.parse(readFileSync(file, 'utf8'))
      project.appid = id
      writeFileSync(file, JSON.stringify(project, null, 2) + '\n')
    }
  }
}

// uni-mp-compiler hashes absolute filenames for unscoped u-i component bindings.
// Resolve once per SFC, before both WXML and JS generation, never edit compiled files.
export function nativeCompilerOptions() {
  if (process.env.NEWPET_STABLE_COMPONENT_IDS !== '1') return {}
  function stableComponentIds(node, context) {
    if (node.type !== 0 || context.scopeId || !context.filename) return // Vue ROOT only
    const input = process.env.UNI_INPUT_DIR
    const file = isAbsolute(context.filename) ? relative(input, context.filename) : context.filename
    const key = file.replaceAll('\\', '/')
    if (isAbsolute(file) || key.startsWith('../')) throw new Error('Unexpected test component path.')
    context.hashId = createHash('sha256').update(key).digest('hex').slice(0, 8)
  }
  return { vueOptions: { template: { compilerOptions: { nodeTransforms: [stableComponentIds] } } } }
}
