import {cursorOK} from './wire-values'

// Stateful per list instance, never shared across customers, stores or refreshes.
// Invalid or duplicate rows cannot partially consume a cursor or pollute the ID set.
export function recordWindow(){
  const cursors=new Set<string>(),ids=new Set<string>()
  function accept<T>(page:{items:T[],next_cursor:string|null},valid:(row:T)=>boolean,id:(row:T)=>string){
    if(!Array.isArray(page?.items)||!cursorOK(page.next_cursor)||
      (page.next_cursor!==null&&(!page.items.length||cursors.has(page.next_cursor))))return false
    const batch=new Set<string>()
    for(const row of page.items){
      if(!valid(row))return false
      const key=id(row)
      if(ids.has(key)||batch.has(key))return false
      batch.add(key)
    }
    if(page.next_cursor)cursors.add(page.next_cursor)
    batch.forEach(k=>ids.add(k))
    return true
  }
  function reset(){cursors.clear();ids.clear()}
  return {accept,reset}
}
