'use strict';
(async()=>{
 const [gate,which='both',pw,chrome]=process.argv.slice(2);
 if(gate!=='--local-fixture'){console.log('Local test harness disabled. No socket opened.');return;}
 if(!['both','http','browser'].includes(which))throw Error('expected both/http/browser');
 const {boot}=require('./test-bin/loopback.cjs'),run=await boot({enabled:true,home:__dirname});
 try{
  if(which!=='browser'){await require('./verify-http.cjs').http(run);}
  if(which!=='http'){await require('./verify-browser.cjs').browser(run,pw,chrome);}
 }finally{await run.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
