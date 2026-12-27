import {isId} from '../../../../shared/wire-values'
import type {components} from '../../api-types'

type Result=components['schemas']['CustomerService']
/** A published result must have a positive decimal wire version and an explicit
 * boolean viewer fact. Never convert null, a JS number, or a legacy projection to false. */
export function currentResultState(row:Pick<Result,'service_customer_status'|'service_result_version'|'service_result_viewed'>):'active'|'read'|'unread'|'invalid'{
  if(row.service_customer_status!=='completed')return 'active'
  if(typeof row.service_result_viewed!=='boolean'||!isId(row.service_result_version))return 'invalid'
  return row.service_result_viewed?'read':'unread'
}
