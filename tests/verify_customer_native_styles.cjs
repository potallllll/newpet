// Inspect the actual mp-weixin page. Passing SFC source or a different page's WXSS is not evidence.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { createRequire } = require('node:module')
const postcss = createRequire(require.resolve('vite/package.json'))('postcss')
const root = path.resolve(__dirname, '..')
const dist = path.resolve(process.argv[2] || path.join(root, 'apps/miniapp/dist/build/mp-weixin'))
const page = 'pages/index/index'
const workbench = 'workbench/pages/index/index'
const read = file => fs.readFileSync(file, 'utf8')
const normalize = value => value.trim().replace(/\s+/g, ' ').replace(/^white$/i, '#fff').replace(/^#ffffff$/i, '#fff')
const rulesFrom = (body, file) => {
  const rules = new Map()
  postcss.parse(body, { from: file }).each(node => {
    if (node.type !== 'rule') return // conditional rules cannot silently replace an unconditional base rule
    for (const selector of node.selectors) {
      const sel = selector.trim(), props = rules.get(sel) || new Map()
      node.each(d => { if (d.type === 'decl') props.set(d.prop, normalize(d.value) + (d.important ? ' !important' : '')) })
      rules.set(sel, props)
    }
  })
  return rules
}
const source = read(path.join(root, 'apps/shared/k2.css'))
const base = rulesFrom(source, 'apps/shared/k2.css')
// These were separate UI functions in the original app, not optional navigation decorations.
for (const k of ['page', '.screen', '.card', '.gate', '.heading', '.row', 'button', 'input', 'textarea', 'picker', '.secondary', '.notice']) assert.ok(base.has(k), 'missing original presentation contract: '+k)
const namespace = '.newpet-customer-surface'
function verifyBase(compiled, surface) {
  const actual = rulesFrom(compiled, surface+'.wxss')
  for (const [selector, props] of base) for (const [key, expected] of props) {
    assert.equal(actual.get(selector)?.get(key), expected, 'original '+surface+' style '+selector+' { '+key+' }')
  }
  return actual
}
function verify(compiled) {
  const actual = verifyBase(compiled, 'customer')
  const nav = actual.get(namespace+' .customer-nav')
  assert.equal(nav?.get('position'), 'fixed', 'native navigation must stay at bottom')
  assert.equal(nav.get('bottom'), '0')
  assert.equal(nav.get('display'), 'flex')
  assert.equal(actual.get(namespace+' .customer-nav-button')?.get('min-height'), '88rpx')
  assert.ok(actual.get(namespace+' .customer-nav-button.selected')?.get('background'), 'visible active navigation state')
  for (const selector of actual.keys()) {
    if (selector.includes('.customer-nav')) assert.ok(selector.startsWith(namespace+' '), 'customer navigation style leaked: '+selector)
  }
}
const wxss=read(path.join(dist,page+'.wxss')), wxml=read(path.join(dist,page+'.wxml'))
verify(wxss)
assert.match(wxml, /class="[^"]*newpet-customer-surface/)
assert.match(wxml, /class="[^"]*customer-nav-button/)
assert.doesNotMatch(read(path.join(dist,workbench+'.wxml')), /newpet-customer-surface|customer-nav-button/)
const staffCss=read(path.join(dist,workbench+'.wxss')), staffRules=verifyBase(staffCss,'workbench')
assert.doesNotMatch(staffCss, /\.customer-nav(?:-button)?\b/)
const staffNavKey=[...staffRules.keys()].find(k=>/^\.staff-nav\.data-v-[a-f0-9]+$/.test(k))
assert.ok(staffNavKey, 'original staff navigation lost its dedicated scope')
const scope=staffNavKey.slice('.staff-nav'.length)
assert.equal(staffRules.get(staffNavKey).get('position'),'fixed')
assert.equal(staffRules.get(staffNavKey).get('display'),'flex')
assert.ok(staffRules.get('.screen'+scope)?.get('padding-bottom')?.includes('safe-area-inset-bottom'))
assert.equal(staffRules.get('.staff-nav button'+scope)?.get('flex'),'1')
assert.throws(()=>verifyBase(staffCss.replace(/\.notice\s*\{[^}]*\}/g,''),'workbench'), /original workbench style/)
// The public entry is a separate native page too. Recovering workbench styles must not relocate them away from entry.
const entry='workbench/pages/entry/index', entryCss=read(path.join(dist,entry+'.wxss'))
verifyBase(entryCss,'entry')
assert.doesNotMatch(entryCss, /\.customer-nav|\.staff-nav/)
// Account gates are native custom components: the page stylesheet cannot
// substitute for their own styles or for a real phone authorization button.
const login='components/K2Login'
const loginMarkup=read(path.join(dist,login+'.wxml'))
verifyBase(read(path.join(dist,login+'.wxss')),'account')
assert.match(loginMarkup, /<button\b[^>]*open-type="getPhoneNumber"[^>]*bindgetphonenumber=/)
assert.match(loginMarkup,/微信一键登录/)
assert.match(loginMarkup,/手机号未绑定/)
assert.match(loginMarkup,/取消换绑/)
assert.match(loginMarkup,/退出登录/)


// Probe completions: omitted original styles, off-scope copies and later incorrect overrides must fail.
assert.throws(()=>verify(wxss.replace(/\.notice\s*\{[^}]*\}/g,'')), /original customer style/)
assert.throws(()=>verify(wxss.replace(/\.heading\s*\{([^}]*)\}/g,'@media (min-width:9999px){.heading{$1}}')), /original customer style/)
assert.throws(()=>verify(wxss+'\nbutton{background:#000}'), /original customer style/)
assert.throws(()=>verify(wxss+'\n.customer-nav-button{flex:1}'), /leaked/)
console.log('PASS native customer WXSS: '+base.size+' original selectors and every declaration; three native pages, isolated customer/staff navigation, native WXML hooks and five negative fixtures.')
