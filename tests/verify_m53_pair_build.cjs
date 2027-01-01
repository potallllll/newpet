// Run with Node 22. Only execute StaffBoarding and its pure input helper built here from trusted HEAD.
const assert = require('node:assert/strict')
const { execFileSync } = require('node:child_process')
const { createHash } = require('node:crypto')
const fs = require('node:fs')
const { tmpdir } = require('node:os')
const { dirname, join, resolve } = require('node:path')
const vm = require('node:vm')

const root = resolve(__dirname, '..')
const read = file => fs.readFileSync(file, 'utf8')
const prefix = name => createHash('sha256').update((name==='index'?'pages/index/':'workbench/pages/index/') + name + '.vue').digest('hex').slice(0, 8)

const checkStartup = require('../apps/shared/check-wechat-startup.cjs')

// Recheck exactly the emitted files and prove that a reverse import, including
// one hidden behind a helper, fails. Only damage disposable copies of the pair.
function checkStartupControls(dir) {
  for (const [role, name] of [['customer', 'CustomerProducts'], ['staff', 'StaffProductOrders']]) {
    const native = join(dir, "miniapp")
    checkStartup(native)
    const root = join(dirname(dir), 'negative-' + role)
    fs.cpSync(native, root, { recursive: true })
    const folder = join(root, role==='staff'?'workbench/pages/index':'pages/index')
    const component = join(folder, name + '.js')
    const body = read(component)
    assert.match(body, /wx\.createComponent\(/)
    fs.writeFileSync(component, 'require("./index.js");' + body)
    assert.throws(() => checkStartup(root), /page\/app used as a module/)
    fs.writeFileSync(component, "require('./helper');" + body)
    assert.throws(() => checkStartup(root), /Missing WeChat dependency/)
    const helper = join(folder, 'helper.js')
    fs.writeFileSync(helper, "require('../index/index')")
    assert.throws(() => checkStartup(root), /page\/app used as a module/)
    fs.writeFileSync(helper, '// require("./index.js") is not an import')
    checkStartup(root)
    // Valid JS still fails the native import constraint: the IDE's second
    // transpilation captured the block-local name on the actual CU01 screen.
    fs.writeFileSync(join(folder, 'projection.js'), 'exports.readableAppointmentList=()=>true')
    for (const local of ['const n = 1', 'const {id:n} = value', 'function local(n) {}']) {
      fs.writeFileSync(helper, "const n=require('./projection.js'); function next(){Promise.resolve().then(() => n.readableAppointmentList());for(const value of []){" + local + "}}")
      assert.throws(() => checkStartup(root), /WeChat import shadowed by local binding/)
    }
    fs.writeFileSync(helper, "const projection=require('./projection.js'); function next(){Promise.resolve().then(() => projection.readableAppointmentList());for(const value of []){const n=1}}")
    checkStartup(root)
    const pageFile = join(folder, 'index.js'), pageBody = read(pageFile)
    fs.writeFileSync(pageFile, pageBody + '\nfunction wrongQueue(){return vendor.nextTickMP()}')
    assert.throws(() => checkStartup(root), /Global native render wait in page/)
    fs.writeFileSync(pageFile, pageBody)
    checkStartup(root)
    // Reproduce both sides of the real-device compatibility failure: modern
    // syntax cannot ship with the IDE pass off, and the pass must stay disabled.
    fs.writeFileSync(helper, 'const unsafe = globalThis?.value')
    assert.throws(() => checkStartup(root), /WeChat script exceeds ES2015 syntax/)
    fs.writeFileSync(helper, 'const safe = 1')
    const project = join(root, 'project.config.json'), original = read(project)
    const config = JSON.parse(original); config.setting.es6 = true
    fs.writeFileSync(project, JSON.stringify(config))
    assert.throws(() => checkStartup(root), /second ES6 pass must be disabled/)
    fs.writeFileSync(project, original)
    checkStartup(root)
    const styles = role === 'customer' ? [name] : [name, 'StaffStock']
    for (const css of styles) {
      const value = read(join(folder, css + '.wxss'))
      assert.doesNotMatch(value, /(?:^|[\s,}>+~])button(?=[.:,{ >])/,
        'WeChat custom components must use class selectors (' + css + ')')
    }
  }
}

function checkBindings(dir) {
  const customer = read(join(dir, 'miniapp/pages/index/index.wxml'))
  const ids = Array.from(customer.matchAll(/ u-i="([^"]+)"/g), m => m[1])
  assert.ok(ids.length > 0)
  assert.deepEqual(ids, ids.map((_, index) => prefix('index') + '-' + index))

  // Use the emitted script, not a reconstruction of its minified field names.
  const file = join(dir, 'miniapp/workbench/pages/index/StaffBoarding')
  const same = x => x
  const vendor = {
    defineComponent: same, unref: x => x && typeof x === 'object' && 'value' in x ? x.value : x, computed: fn => ({ get value() { return fn() } }),
    t: same, o: same, p: same, localClock: value=>value||"2026-12-01 10:00:00", e: (...parts) => Object.assign({}, ...parts),
    f: (items, fn) => items.map((item, index) => fn(item, index, index))
  }
  const inputs = {}
  vm.runInNewContext(read(join(dirname(file), 'input-event.js')), { exports: inputs }, { timeout: 2000 })
  assert.equal(typeof inputs.switchValue, 'function')
  assert.equal(inputs.switchValue({detail:{value:true}}, false), true)
  assert.equal(inputs.switchValue({detail:{value:'false'}}, false), false)
  let component
  vm.runInNewContext(read(file + '.js'), {
    require(id) {
      if (id === './input-event.js') return inputs
      assert.equal(id, '../../../common/vendor.js')
      return vendor
    },
    wx: { createComponent(def) { component = def } }
  }, { timeout: 2000 })
  const pets = [1, 2].map(id => ({ id, petId: id, name: 'Fixture '+id, selected: true, belongings: [], pictures: [] }))
  // Model shape must match the runtime Vue refs. Two populated loops here intentionally
  // stress distinct nested component IDs; this is compiler binding coverage, not a business fixture.
  const box=value=>({value})
  const render = component.setup({ work: {
    rows: box([]), matches: box([]), admission: box({ pets }), admissionPosting: box(false), admissionFocus: box(1), focusAdmissionPet(){}, checkout: box({ items: pets }), petName: String, petSubtitle:()=>"",
    siblings: box([]), row: box({pet_id:"1",care_timeline:[],boarding_belongings:[]}), order: box({ settlements: [] }), estimate: String,
    rateOpen:box(false), view:box("in_store"), care:box(null)
  } },{emit(){}})
  const data = render({}, [])
  const xml = read(file + '.wxml')
  // Resolve each native component's closest *actual* WXML loop. ST50 has
  // a separate list of selectable pets before the two per-pet time inputs;
  // it must not be mistaken for the loop supplying the component IDs.
  const ast=require('@vue/compiler-dom').parse(xml,{comments:false}),bindings=[]
  const attr=(n,k)=>n.props.find(p=>p.type===6&&p.name===k)?.value?.content
  function traverse(n,owner){
    if(n.type===1){
      if(attr(n,'wx:for-item')==='p'){
        const source=attr(n,'wx:for')?.match(/^{{(\w+)}}$/);assert.ok(source,'unexpected pet loop source')
        owner=source[1]
      }
      if(n.tag==='boarding-time')bindings.push({id:attr(n,'u-i'),owner})
    }
    for(const child of n.children||[])traverse(child,owner)
  }
  traverse(ast,null)
  assert.equal(bindings.length,5)
  assert.equal(bindings[0].owner,bindings[1].owner)
  assert.equal(bindings[3].owner,bindings[4].owner)
  assert.notEqual(bindings[0].owner,bindings[3].owner)
  bindings.forEach(({id,owner},index)=>{
    const key=prefix('StaffBoarding')+'-'+index
    if(index===2){assert.equal(owner,null);assert.equal(id,key);return}
    const match=id.match(/^{{p\.(\w+)}}$/);assert.ok(match,'per-pet native binding missing')
    const mapped=data[owner];assert.equal(mapped.length,2)
    mapped.forEach((item,i)=>assert.equal(item[match[1]],key+'-'+i))
  })
}

function build(parent, extra) {
  fs.mkdirSync(parent)
  const dir = join(parent, 'pair')
  function run(action, ...args) {
    return JSON.parse(execFileSync('python', ['-B', 'scripts/miniapp_test_pair.py', action,
      '--directory', dir, '--synthetic', ...args], { cwd: root, env: { ...process.env, ...extra } }))
  }
  const result = run('build')
  assert.equal(result.release_ready, false)
  assert.deepEqual(run('verify', '--sha256', result.manifest_sha256), result)
  checkBindings(dir)
  checkStartupControls(dir)
  return result
}

const cache = fs.realpathSync(tmpdir())
const temp = fs.mkdtempSync(join(cache, 'newpet-m53-'))
try {
  const first = build(join(temp, 'a'), {})
  const second = build(join(temp, 'another parent'), {
    VITE_SENTINEL: 'not-for-output', UNI_OUTPUT_DIR: 'ignored', VITE_NEWPET_LOCAL_REFUND_POSTING: 'true'
  })
  // Each verify() recomputed the complete file trees, including JS and WXML.
  assert.deepEqual(second, first)
  console.log('PASS two clean unified builds, independent manifest recheck and native bindings:', first.manifest_sha256)
} finally {
  assert.equal(fs.realpathSync(temp), temp)
  assert.equal(dirname(temp), cache)
  fs.rmSync(temp, { recursive: true, force: true })
}
