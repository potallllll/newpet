'use strict'
// Optional desktop Chromium smoke for the real Vue comparison component.
// Supply PLAYWRIGHT_MODULE (playwright-core package, installed separately) and, if
// not using its bundled Chromium, CHROMIUM_EXECUTABLE. No product dependency or network.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
const {parse,compileScript}=require('@vue/compiler-sfc'),{build}=require('esbuild'),{PNG}=require('pngjs')
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright-core')
const dir=path.resolve(__dirname,'../apps/miniapp/src/pages/index'),sfc=path.join(dir,'ServicePhotos.vue')
const original=fs.readFileSync(sfc,'utf8')
const native=tag=>tag==='button'||tag==='template'
const parsed=parse(original,{filename:sfc,templateParseOptions:{isNativeTag:native}})
assert.deepEqual(parsed.errors,[])
const driver=[
  "import {createApp,h} from 'vue';import Gallery from './ServicePhotos.vue';import {photoReaderKey} from './service-photos';",
  "const photo=(comparison_group,media_stage,media_asset_ref)=>({comparison_group,media_stage,media_asset_ref});",
  "const scope={store:'41',user:'51',pet:'31',service:'21',version:'1'},row={service_customer_status:'completed',media:[photo('skin','before','1'),photo('skin','after','2'),photo('coat','before','3'),photo('coat','after','4')]};",
  "const app=createApp({render:()=>h(Gallery,{row,scope,mode:'result',current:()=>true})});",
  "for(const [k,t] of [['view','div'],['text','span']])app.component(k,{render(){return h(t,null,this.$slots.default?.())}});",
  "app.component('image',{inheritAttrs:false,render(){return h('img',{...this.$attrs,style:[this.$attrs.style,{objectFit:'contain'}]})}});",
  "app.component('slider',{inheritAttrs:false,props:['value','min','max','step'],emits:['changing','change'],render(){return h('input',{...this.$attrs,...this.$props,type:'range',onInput:e=>this.$emit('changing',{detail:{value:+e.target.value}}),onChange:e=>this.$emit('change',{detail:{value:+e.target.value}})})}});",
  "window.used=0;window.freed=0;const colors={1:'#ff0000',2:'#0000ff',3:'#00ff00',4:'#ffff00'};app.provide(photoReaderKey,{open(slot){window.used++;const c=document.createElement('canvas');c.width=512;c.height=256;const x=c.getContext('2d');x.fillStyle=colors[slot.asset];x.fillRect(0,0,c.width,c.height);return {cancel(){},result:new Promise(ok=>c.toBlob(b=>{const src=URL.createObjectURL(b);ok({slot,src,release(){URL.revokeObjectURL(src);window.freed++}})},'image/png'))}}});app.mount('#app');"
].join('\n')
const css=parsed.descriptor.styles.map(x=>x.content.replace(/(\d+)rpx/g,(_,n)=>Number(n)/7.5+'vw')).join('\n')
const pixel=(png,x)=>Array.from(png.data.subarray((Math.round(png.height*.5)*png.width+Math.round(png.width*x))*4,(Math.round(png.height*.5)*png.width+Math.round(png.width*x))*4+3))
async function main(){
  const r=await build({stdin:{contents:driver,resolveDir:dir},bundle:true,platform:'browser',write:false,format:'iife',
    define:{'process.env.NODE_ENV':'"production"','__VUE_OPTIONS_API__':'true','__VUE_PROD_DEVTOOLS__':'false','__VUE_PROD_HYDRATION_MISMATCH_DETAILS__':'false'},
    plugins:[{name:'browser-sfc',setup(b){
      b.onLoad({filter:/ServicePhotos\.vue$/},a=>({contents:compileScript(parsed.descriptor,{id:'photo-witness',inlineTemplate:true,templateOptions:{compilerOptions:{isNativeTag:native}}}).content,loader:'ts',resolveDir:dir}))
    }}]})
  const browser=await chromium.launch({headless:true,...(process.env.CHROMIUM_EXECUTABLE?{executablePath:process.env.CHROMIUM_EXECUTABLE}:{})})
  const sizes=[[320,568],[375,812],[430,932]],scales=[1,1.5,2],red=[255,0,0],blue=[0,0,255],green=[0,255,0],yellow=[255,255,0];let count=0,totalFrames=0
  try{
    for(const [w,h] of sizes)for(const scale of scales){
      const p=await browser.newPage({viewport:{width:w,height:h},deviceScaleFactor:1});const network=[],errors=[]
      await p.route(/^https?:\/\//,route=>{network.push(route.request().url());return route.abort()});p.on('pageerror',e=>errors.push(e.message))
      await p.setContent('<html><head><meta charset="utf-8"><style>body{margin:5px;font-family:sans-serif;font-size:'+16*scale+'px}button{font:inherit}input[type=range]{display:block;width:95%}'+css+'</style></head><body><main id="app"></main></body></html>')
      await p.addScriptTag({content:r.outputFiles[0].text})
      const click=t=>p.getByRole('button',{name:t,exact:true}).click({timeout:2500})
      const sel=p.getByRole('slider'),canvas=p.locator('.canvas')
      async function expectPair(left,right){
        await p.waitForFunction(()=>document.querySelector('.canvas')?.querySelectorAll('img').length===2&&[...document.querySelectorAll('.canvas img')].every(i=>i.complete&&i.naturalWidth===512),null,{timeout:2500})
        const png=PNG.sync.read(await canvas.screenshot());assert.deepEqual(pixel(png,.33),left);assert.deepEqual(pixel(png,.67),right)
      }
      await click('查看本组照片');await expectPair(red,blue)
      await sel.scrollIntoViewIfNeeded();const rect=await sel.boundingBox();const x=rect.x+rect.width*.5,y=rect.y+rect.height*.5
      await p.mouse.move(x,y);await p.mouse.down();await p.mouse.move(rect.x+rect.width*.81,y,{steps:6});await p.mouse.up()
      if(process.env.NEWPET_PHOTO_UI_EVIDENCE_DIR){const out=path.resolve(process.env.NEWPET_PHOTO_UI_EVIDENCE_DIR);fs.mkdirSync(out,{recursive:true});await p.screenshot({path:path.join(out,'synthetic-component-dragged-'+w+'-'+scale+'.png')})}
      const dragged=Number(await sel.inputValue());assert.ok(dragged>70&&dragged<92);await expectPair(red,red)
      await sel.focus();await p.keyboard.press('ArrowLeft');assert.equal(Number(await sel.inputValue()),dragged-1)
      await click('查看护理后');await expectPair(blue,blue)
      await click('选择毛发照片');await click('查看本组照片');await expectPair(green,yellow);assert.equal(await sel.inputValue(),'50')
      await click('选择皮肤照片');await click('查看本组照片');await expectPair(blue,blue);assert.equal(await sel.inputValue(),'0')
      await click('查看护理前');await expectPair(red,red);await click('收起本组照片')
      const stats=await p.evaluate(()=>({used:window.used,freed:window.freed,overflow:document.documentElement.scrollWidth>window.innerWidth}))
      assert.deepEqual(stats,{used:6,freed:6,overflow:false});assert.deepEqual(network,[]);assert.deepEqual(errors,[])
      totalFrames+=stats.used;await p.close();count++
    }
    console.log(JSON.stringify({chromium:browser.version(),viewportScaleCases:count,syntheticPngFrames:totalFrames,externalRequests:0,pixelSourceChecks:'left/right, full-before, full-after, second group, persisted divider',realWeChat:false}))
  }finally{await browser.close()}
}
main().catch(e=>{console.error(e);process.exitCode=1})
