import { defineConfig } from 'vite'
import uni from '@dcloudio/vite-plugin-uni'
import { integrationAppId } from '../shared/test-appid.mjs'

export default defineConfig({ plugins: [uni(), integrationAppId('customer')] })
