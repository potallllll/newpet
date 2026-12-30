// Static check of our freshly built uni-app WeChat output. Never run generated code here.
// WeChat registers a page through app.json and a component through usingComponents.
// When page and child both import the same external CSS, Rollup can put that style
// in the page chunk and emit a reverse require("./index.js") in the component.
const { readFileSync, readdirSync } = require('node:fs')
const { join, posix } = require('node:path')
const ts = require('typescript')
const acorn = require('acorn')

// The WeChat IDE performs an additional block-scope / async lowering pass.
// A CommonJS import and a local shadow inside an async block are valid JS,
// but that pass can hoist the local into the function containing a callback
// that actually uses the *outer* import. Fail on any emitted import collision,
// in either package, before an integrity check disappears at runtime.
function checkImportBindings(source, file) {
  const imports = new Set(), importDeclarations = new Set()
  function bindingNames(name) {
    if (!name) return []
    if (ts.isIdentifier(name)) return [name.text]
    if (ts.isArrayBindingPattern(name) || ts.isObjectBindingPattern(name))
      return name.elements.flatMap(e => bindingNames(e.name))
    return []
  }
  for (const statement of source.statements) {
    if (!ts.isVariableStatement(statement)) continue
    for (const d of statement.declarationList.declarations) {
      const v = d.initializer
      if (v && ts.isCallExpression(v) && ts.isIdentifier(v.expression) && v.expression.text === 'require') {
        importDeclarations.add(d)
        for (const name of bindingNames(d.name)) imports.add(name)
      }
    }
  }
  if (!imports.size) return
  function walk(node) {
    if (!importDeclarations.has(node) && (ts.isVariableDeclaration(node) || ts.isParameter(node) ||
      ts.isFunctionDeclaration(node) || ts.isFunctionExpression(node) ||
      ts.isClassDeclaration(node) || ts.isClassExpression(node))) {
      for (const name of bindingNames(node.name))
        if (imports.has(name)) throw Error('WeChat import shadowed by local binding: ' + file + ': ' + name)
    }
    ts.forEachChild(node, walk)
  }
  walk(source)
}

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
    checkImportBindings(source, file)
    function visit(node) {
      // The two native page shells must wait for their own $nextTick. The
      // compiler emits nextTickMP for a global wait across unrelated pages.
      if (native.has(file) && ts.isCallExpression(node) && ts.isPropertyAccessExpression(node.expression) &&
          node.expression.name.text === 'nextTickMP') throw Error('Global native render wait in page: ' + file)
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
    // The upload parser rejected optional chaining when the IDE ES6 pass was
    // disabled. Require the exact emitted syntax target, without running code.
    try { acorn.parse(read(file), { ecmaVersion: 2015, sourceType: 'script' }) }
    catch (error) { throw Error('WeChat script exceeds ES2015 syntax: ' + file + ': ' + error.message) }
  }
  // Compare each emitted component edge, including subpackages: two SFCs sharing
  // one external template can otherwise compile successfully with one WXML missing.
  const pending=pages.map(path=>[path,false]), visited=new Set()
  while(pending.length){
    const [entry,component]=pending.pop(), identity=entry+':'+component
    if(visited.has(identity))continue
    visited.add(identity)
    for(const ext of ['.js','.json','.wxml'])if(!read(entry+ext).trim())throw Error('Empty native entry '+entry+ext)
    const cfg=JSON.parse(read(entry+'.json'))
    if((cfg.component||false)!==component)throw Error('Invalid native object kind: '+entry)
    for(const ref of Object.values(cfg.usingComponents||{})){
      const target=posix.normalize(ref.startsWith('/')?ref.slice(1):posix.join(posix.dirname(entry),ref))
      if(target.startsWith('../')||target==='..')throw Error('Unsafe native component reference')
      pending.push([target,true])
    }
  }
  const setting = JSON.parse(read('project.config.json')).setting
  if (setting?.urlCheck !== true || setting.ignoreDevUnusedFiles !== false) {
    throw Error('WeChat build must check domains and retain development dependencies')
  }
  if (setting.es6 !== false) throw Error('WeChat IDE second ES6 pass must be disabled')
}

module.exports = checkStartup
if (require.main === module) checkStartup(process.env.UNI_OUTPUT_DIR || 'dist/build/mp-weixin')
