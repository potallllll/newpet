<template>
  <view class="photos np-widget fd-photos" aria-label="本次服务照片">
    <text class="subtitle np-heading"><view class="np-glyph-tile" aria-hidden="true"><view class="np-glyph np-i-photo"/></view>{{ mode==='album'?'本次服务照片':'护理前后照片' }}</text>
    <text v-if="mode==='album'" class="note np-note">这里只显示本次服务，不是宠物的全部历史照片。</text>
    <text v-if="groups===null" class="note np-note">照片信息无法核对，请重新打开本次服务。</text>
    <text v-else-if="!groups.length" class="note np-note fd-photo-empty">本次服务未记录照片。</text>
    <template v-else>
      <view class="tabs fd-photo-tabs">
        <button v-for="g in groups" :key="g.part" class="secondary np-action np-secondary np-inline" size="mini" :class="{'fd-selected':active?.part===g.part}"
          :aria-label="'选择'+g.label+'照片'" @click="select(g.part)">{{g.label}}</button>
      </view>
      <view v-if="active" class="group">
        <view class="fd-between fd-photo-group"><text>第 {{(groups?.findIndex(g=>g.part===active?.part)??0)+1}} / {{groups?.length}} 组 · {{active.label}}</text><text class="fd-flag" :class="active.before&&active.after?'go':'wait'">{{active.before&&active.after?'可对比':active.before?'仅护理前':'仅护理后'}}</text></view>
        <text v-if="!reader" class="note np-note">照片已记录，当前暂不支持预览。</text>
        <template v-else>
          <button v-if="!opened" class="secondary np-action np-secondary" @click="open()">查看本组照片</button>
          <template v-else>
            <view v-if="beforeSrc&&afterSrc" class="pair">
              <view class="canvas" :aria-label="active.label+'护理前后对比'">
                <image v-for="tile in layers" :key="tile.key" class="layer" :src="tile.src" mode="aspectFit"
                  :show-menu-by-longpress="false" :aria-label="tile.side==='before'?'护理前':'护理后'"
                  :style="tile.side==='before'?{clipPath:'inset(0 '+(100-position)+'% 0 0)'}:{}" @error="tile.onError?.()"/>
                <view aria-hidden="true" class="divider" :style="{left:position+'%'}"><text class="fd-handle">↔</text></view>
                <view aria-hidden="true" class="fd-photo-label before">护理前</view><view aria-hidden="true" class="fd-photo-label after">护理后</view>
              <slider class="fd-photo-slider" :value="position" :min="0" :max="100" :step="1" :aria-label="active.label+'护理前后分界'"
                @changing="slide($event)" @change="slide($event)"/>
              </view>
              <text class="note fd-photo-help">左右拖动分界查看；也可使用下方按钮。</text>
              <view class="actions">
                <button size="mini" class="secondary np-action np-secondary np-inline" @click="place(100)">查看护理前</button>
                <button size="mini" class="secondary np-action np-secondary np-inline" @click="place(0)">查看护理后</button>
              </view>
            </view>
            <template v-else>
              <view v-for="tile in singles" :key="tile.side" class="single">
                <text>{{tile.side==='before'?'护理前':'护理后'}}</text>
                <image v-if="tile.src" :key="tile.key" class="solo" mode="aspectFit" :src="tile.src"
                  :show-menu-by-longpress="false" :aria-label="tile.side==='before'?'护理前单图':'护理后单图'" @error="tile.onError?.()"/>
                <text v-else-if="tile.status==='failed'" class="note np-note">这张照片暂不可用。</text>
                <text v-else class="note np-loading np-note">正在读取照片…</text>
              </view>
            </template>
            <button v-if="hasFailure" class="secondary np-action np-secondary" @click="retry()">重试不可用照片</button>
            <button class="secondary np-action np-secondary" @click="close()">收起本组照片</button>
          </template>
        </template>
      </view>
    </template>
  </view>
</template>
<script setup lang="ts">
import {computed,inject,onBeforeUnmount,ref,shallowRef,watch} from 'vue'
import {localFrame,matches,photoGroups,photoReaderKey} from './service-photos'
import type {Frame,FrameRead,Part,PhotoScope,PhotoSlot,Result,Side} from './service-photos'
type ViewState={status:'loading'|'ready'|'failed',src?:string,key?:number,onError?:()=>void}
const props=defineProps<{row:Result,scope:PhotoScope,mode:'result'|'album',current:(slot:PhotoSlot)=>boolean}>()
const reader=inject(photoReaderKey,null)
const sides:Side[]=['before','after']
const groups=computed(()=>photoGroups(props.row.media))
const chosen=ref<Part|null>(null),opened=ref(false)
const active=computed(()=>groups.value?.find(g=>g.part===chosen.value)??groups.value?.[0]??null)
const positions=ref<Partial<Record<Part,number>>>({})
const position=computed(()=>active.value?positions.value[active.value.part]??50:50)
const state=shallowRef<Partial<Record<Side,ViewState>>>({})
const beforeSrc=computed(()=>state.value.before?.src),afterSrc=computed(()=>state.value.after?.src)
// Each native error callback closes over the immutable rendered frame, not a mutable current slot.
const layers=computed(()=>(['after','before'] as Side[]).map(side=>({side,...state.value[side]})))
const singles=computed(()=>sides.filter(side=>active.value?.[side]).map(side=>({side,...state.value[side]})))
const hasFailure=computed(()=>sides.some(s=>state.value[s]?.status==='failed'))
const leases=new Map<Side,Frame>(),jobs=new Map<Side,FrameRead>()
let generation=0,frameSerial=0
function dispose(f:Frame|undefined){try{f?.release()}catch{/* disposal must not reveal paths or trap the page */}}
function close(){
  ++generation;opened.value=false;state.value={}
  for(const task of jobs.values())try{task.cancel()}catch{/* stale results are still discarded */}
  jobs.clear();for(const frame of leases.values())dispose(frame);leases.clear()
}
function select(part:Part){if(active.value?.part!==part){close();chosen.value=part}}
function place(n:number){if(active.value&&Number.isFinite(n))positions.value[active.value.part]=Math.max(0,Math.min(100,Math.round(n)))}
function slide(e:{detail?:{value?:number}}){if(typeof e.detail?.value==='number')place(e.detail.value)}
function mark(s:Side,value:ViewState){state.value={...state.value,[s]:value}}
function failed(s:Side,frame:Frame){
  if(leases.get(s)!==frame)return
  leases.delete(s);mark(s,{status:'failed'});dispose(frame)
}
async function read(side:Side){
  const g=active.value,asset=g?.[side];if(!g||!asset||!reader||jobs.has(side)||leases.has(side))return
  const gen=generation,slot:PhotoSlot=Object.freeze({...props.scope,part:g.part,side,asset})
  const valid=()=>gen===generation&&opened.value&&props.current(slot)
  if(!valid())return
  mark(side,{status:'loading'})
  let task:FrameRead|undefined
  try{
    task=reader.open(slot);jobs.set(side,task)
    const frame=await task.result
    if(!valid()||jobs.get(side)!==task){dispose(frame);return}
    if(!frame||typeof frame.release!=='function'||!matches(frame.slot,slot)||!localFrame(frame.src)){
      dispose(frame);mark(side,{status:'failed'});return
    }
    leases.set(side,frame);mark(side,{status:'ready',src:frame.src,key:++frameSerial,onError:()=>failed(side,frame)})
  }catch{if(valid())mark(side,{status:'failed'})}
  finally{if(jobs.get(side)===task)jobs.delete(side)}
}
function open(){if(opened.value||!active.value)return;opened.value=true;for(const s of sides)void read(s)}
function retry(){for(const s of sides)if(state.value[s]?.status==='failed')void read(s)}
watch(()=>[props.scope,props.row,props.mode],()=>{close();positions.value={};chosen.value=null},{flush:'sync'})
onBeforeUnmount(close)
</script>
<style scoped>
.photos{margin:16rpx 0}.subtitle,.note{display:block}.subtitle{font-weight:600}
.note{margin:8rpx 0;color:var(--np-color-text-secondary)}.tabs,.actions{display:flex;flex-wrap:wrap;gap:10rpx;margin:10rpx 0}
.group{margin-top:14rpx}.canvas{position:relative;overflow:hidden;height:310rpx;background:var(--np-color-surface-subtle)}
.layer,.divider{position:absolute;top:0;bottom:0}.layer{left:0;height:100%;width:100%}
.divider{border-left:3px solid var(--np-color-brand-strong);pointer-events:none}.solo{display:block;width:100%;height:310rpx}

.fd-photos{margin:22px 0 14px}.fd-photo-empty{display:block;padding:16px;border-radius:16px;background:white;border:1px solid #efe8e0}.fd-photo-tabs{display:flex;flex-wrap:wrap;gap:3px;padding:3px;border-radius:13px;background:#f0e9e0}
.fd-photo-tabs button{flex:1;min-width:44px;min-height:44px;margin:0;border:0;border-radius:10px;background:transparent;padding:6px 10px}
.fd-photo-tabs .fd-selected{background:#fff;color:#8a431b;font-weight:650}
.fd-photo-group{font-size:14px;color:#655b53;gap:8px;padding:10px 0}
.fd-photos .canvas,.fd-photos .solo{width:100%;height:75vw;max-height:390px;border-radius:14px;background:#f0e9e0}
.fd-photos .canvas{isolation:isolate}.fd-photos .divider{z-index:2;border-left:2px solid #fff;pointer-events:none}
.fd-handle{position:absolute;top:50%;left:-17px;transform:translateY(-50%);display:flex;align-items:center;justify-content:center;width:32px;height:32px;border:1px solid #a28566;border-radius:50%;background:#fff;color:#70401c;font-weight:700}
.fd-photo-label{position:absolute;bottom:8px;z-index:2;padding:2px 7px;border-radius:99px;background:#fff;color:#594331;font-size:12px;line-height:1.5;pointer-events:none}
.fd-photo-label.before{left:8px}.fd-photo-label.after{right:8px}
.fd-photo-slider{position:absolute;z-index:3;top:calc(50% - 23px);left:0;right:0;box-sizing:border-box;width:100%;height:46px;margin:0;padding:0;opacity:0}
.canvas:focus-within .fd-handle{outline:2px solid #8a431b;outline-offset:2px}
.fd-photo-help{display:block;font-size:13px;margin:6px 0}
</style>
