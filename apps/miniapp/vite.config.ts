import { defineConfig } from 'vite'
import uni from '@dcloudio/vite-plugin-uni'
import { compiledAppIdentity, nativeCompilerOptions } from '../shared/test-appid.mjs'

// The native IDE transpiles the shipped JS again. Its async/ES6 pass can bind
// a short mangled CommonJS import to a different block-local variable.
export default defineConfig({
  build: { minify: 'terser', terserOptions: { mangle: false } },
  plugins: [uni(nativeCompilerOptions()), compiledAppIdentity()]
})
