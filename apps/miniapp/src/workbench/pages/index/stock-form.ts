import type {components} from '../../api-types'
type S=components['schemas']
export type Category=S['Category']
export type Product=S['ProductStaff']
export type Intake=S['StockIntakeDraft']

export const localDraftNotice='草稿中的商品和数量只保存在当前设备。换设备不会带过去；确认入库前，库存不会改变。'
export const blankProduct=(category='')=>({id:'',version:'',category,name:'',spec:'',originalSpec:'',price:'',
  description:'',enabled:true,recommended:false,feed:false,media:[] as string[]})
export type ProductForm=ReturnType<typeof blankProduct>
export function productFormOf(p:Product):ProductForm{
  return {id:p.sku_id,version:p.row_version,category:p.product_category_id,name:p.product_name,
    spec:p.sku_spec_values?.label??'',originalSpec:p.sku_spec_values?.label??'',price:p.sale_price,description:p.product_description??'',
    enabled:p.product_enabled,recommended:p.is_recommended,feed:p.boarding_feed_enabled,media:[...p.product_image_refs]}
}
function requiredText(v:string,max:number,title:string){
  if(typeof v!=='string'||!v.trim()||[...v].length>max)throw new Error('请填写'+title+'（最多 '+max+' 字）。')
  return v
}
export function money(v:string){
  const s=String(v).trim()
  if(!/^(0|[1-9]\d{0,16})(\.\d{1,2})?$/.test(s))throw new Error('请填写非负金额，最多两位小数。')
  const [y,c='']=s.split('.')
  return y+'.'+c.padEnd(2,'0')
}
export function productBody(f:ProductForm):S['ProductInput']{
  if(!/^[1-9]\d{0,19}$/.test(f.category))throw new Error('请选择本店分类。')
  const spec=f.spec===''?null:{label:requiredText(f.spec,128,'规格')}
  return {product_category_id:f.category,product_name:requiredText(f.name,128,'商品名'),
    sale_price:money(f.price),...(!f.id||f.spec!==f.originalSpec?{sku_spec_values:spec}:{}),
    product_description:f.description===''?null:requiredText(f.description,2000,'商品介绍'),
    product_enabled:f.enabled,boarding_feed_enabled:f.feed,is_recommended:f.recommended,
    ...(!f.id?{product_image_refs:[...f.media]}:{})}
}
export type Line={key:string;kind:'existing'|'new';sku:string;title:string;qty:string;cost:string;product:ProductForm}
export const blankLine=(kind:Line['kind'],category=''):Line=>({key:Date.now().toString(36)+'-'+Math.random().toString(36).slice(2),
  kind,sku:'',title:'',qty:'',cost:'',product:blankProduct(category)})
export const invalidIntakeQuantity='入库数量须为大于 0 的整数（最多 2147483647）。'
export function validIntakeQuantity(value:string){const q=String(value).trim();return /^[1-9]\d{0,9}$/.test(q)&&Number(q)<=2147483647}
export function lineBody(row:Line):S['IntakeLine']{
  const q=String(row.qty).trim()
  if(!validIntakeQuantity(q))throw new Error(invalidIntakeQuantity)
  const amounts={stock_intake_quantity:Number(q),...(String(row.cost).trim()===''?{}:{purchase_unit_price:money(row.cost)})}
  if(row.kind==='new')return {...amounts,new_product:productBody(row.product)}
  if(!/^[1-9]\d{0,19}$/.test(row.sku))throw new Error('请选择商品。')
  return {...amounts,sku_id:row.sku}
}
