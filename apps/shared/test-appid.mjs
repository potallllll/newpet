import { readFileSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'

// The native IDE reads project.config.json. Keep role-specific test overrides out of source manifests.
export function integrationAppId(role) {
  const customer = process.env.NEWPET_TEST_CUSTOMER_APPID
  const staff = process.env.NEWPET_TEST_STAFF_APPID
  if (customer && customer === staff) throw new Error('Two distinct integration AppIDs are required.')
  const id = role === 'customer' ? customer : staff
  if (id && !/^wx[0-9a-f]{16}$/.test(id)) throw new Error('Invalid integration AppID.')
  return {
    name: 'newpet-integration-appid',
    enforce: 'post',
    closeBundle() {
      if (!id) return
      const file = resolve(process.env.UNI_OUTPUT_DIR || 'dist/build/mp-weixin', 'project.config.json')
      const project = JSON.parse(readFileSync(file, 'utf8'))
      project.appid = id
      writeFileSync(file, JSON.stringify(project, null, 2) + '\n')
    }
  }
}
