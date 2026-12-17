// Perturb only the client-side delivery of a previously committed synthetic local HTTP receipt.
// This is not an alternate server, and cannot mark a write as successful.
const assert=require('node:assert/strict')
module.exports=async function stillUnconfirmed(pending,retry,reply,mutations,refusals=[]){
  const first=pending.value
  assert.ok(first?.key&&first.body&&reply?.data?.data)
  const shape=JSON.stringify(first.body),real=global.uni.request
  for(const fields of mutations)assert.notDeepEqual({...reply.data.data,...fields},reply.data.data,'receipt mutation must alter its source')
  const bad=mutations.map(fields=>({...reply,data:{...reply.data,data:{...reply.data.data,...fields}}}))
  try{
    for(const response of [...bad,{...reply,data:{data:null}},
      {statusCode:400,header:{},data:{code:'INVALID_REQUEST'}},...refusals]){
      const sent=[]
      global.uni.request=async r=>{
        if(r.method==='GET')return real(r)
        sent.push({sameKey:r.header['Idempotency-Key']===first.key,sameBody:JSON.stringify(r.data)===shape})
        return response
      }
      await retry()
      assert.deepEqual(sent,[{sameKey:true,sameBody:true}])
      assert.ok(pending.value?.key===first.key,'an uncertain receipt must retain the original attempt')
    }
  }finally{global.uni.request=real}
}
