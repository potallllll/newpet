import { defineConfig } from 'vite'
import uni from '@dcloudio/vite-plugin-uni'
import { integrationAppId, testPairOptions } from '../shared/test-appid.mjs'

export default defineConfig({ plugins: [uni(testPairOptions()), integrationAppId('customer')] })
