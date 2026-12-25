import { defineConfig } from 'vite'
import uni from '@dcloudio/vite-plugin-uni'
import { compiledAppIdentity, nativeCompilerOptions } from '../shared/test-appid.mjs'

export default defineConfig({ plugins: [uni(nativeCompilerOptions()), compiledAppIdentity()] })
