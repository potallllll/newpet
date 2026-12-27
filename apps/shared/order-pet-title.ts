// IDs come only from the authorized original projection. Display labels are never used as resource keys.
export function orderPetTitle(ids:(string|null)[],profiles:ReadonlyArray<{pet_id:string,pet_name:string}>):string{
 const unique=[...new Set(ids.filter((s):s is string=>!!s))]
 const known=unique.flatMap(id=>{const p=profiles.find(v=>v.pet_id===id&&v.pet_name);return p?[p]:[]})
 if(!known.length)return ''
 const names=known.map(p=>known.some(o=>o.pet_id!==p.pet_id&&o.pet_name===p.pet_name)?p.pet_name+'（宠物 '+p.pet_id+'）':p.pet_name)
 return names.join('、')+(known.length<unique.length?' 等 '+unique.length+' 只':'')
}
