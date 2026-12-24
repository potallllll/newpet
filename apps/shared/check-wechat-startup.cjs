// Static check of our freshly built uni-app WeChat output. Never run generated code here.
// WeChat registers a page through app.json and a component through usingComponents.
// When page and child both import the same external CSS, Rollup can put that style
// in the page chunk and emit a reverse require("./index.js") in the component.
const { readFileSync, readdirSync } = require('node:fs')
const { join, posix } = require('node:path')
const ts = require('typescript')

function checkStartup(root) {
  const read = file => readFileSync(join(root, file), 'utf8')
  const app = JSON.parse(read('app.json'))
  const pages = [...app.pages, ...(app.subPackages || app.subpackages || []).flatMap(g => g.pages.map(p => g.root + '/' + p))]
  if (!Array.isArray(pages) || !pages.length) throw Error('Missing WeChat pages')
  const native = new Set(['app.js', ...pages.map(page => page + '.js')])
  const files = new Set(readdirSync(root, { recursive: true })
    .filter(name => name.endsWith('.js')).map(name => name.replaceAll('\\', '/')))
  for (const entry of native) {
    if (!files.has(entry)) throw Error('Missing WeChat entry ' + entry)
  }
  // Check every module, not only direct component imports. A utility that imports
  // a page would reintroduce exactly the same startup side effect.
  for (const file of files) {
    const source = ts.createSourceFile(file, read(file), ts.ScriptTarget.ESNext, false, ts.ScriptKind.JS)
    if (source.parseDiagnostics.length) throw Error('Unparseable WeChat script ' + file)
    function visit(node) {
      if (ts.isCallExpression(node) && ts.isIdentifier(node.expression) && node.expression.text === 'require') {
        const args = node.arguments
        if (args.length !== 1 || !ts.isStringLiteralLike(args[0]) || !/^\.\.?\//.test(args[0].text)) {
          throw Error('Unsupported WeChat require in ' + file)
        }
        const target = posix.join(posix.dirname(file), args[0].text)
        const dependency = target.endsWith('.js') ? target : target + '.js'
        if (native.has(dependency)) throw Error('WeChat page/app used as a module: ' + file + ' -> ' + dependency)
        if (!files.has(dependency)) throw Error('Missing WeChat dependency in ' + file)
      }
      ts.forEachChild(node, visit)
    }
    visit(source)
  }
  const setting = JSON.parse(read('project.config.json')).setting
  if (setting?.urlCheck !== true || setting.ignoreDevUnusedFiles !== false) {
    throw Error('WeChat build must check domains and retain development dependencies')
  }
}

module.exports = checkStartup
if (require.main === module) checkStartup(process.env.UNI_OUTPUT_DIR || 'dist/build/mp-weixin')
