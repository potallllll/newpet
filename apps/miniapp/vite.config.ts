import { defineConfig } from 'vite'
import uni from '@dcloudio/vite-plugin-uni'
import { compiledAppIdentity, nativeCompilerOptions } from '../shared/test-appid.mjs'

// Lower the native bundle ourselves and disable the IDE second ES6 pass in
// manifest.json. An iOS real-device preview crashed during startup with that
// pass enabled; disabling it without lowering syntax also failed upload. Keep
// module binding names stable and verify every emitted script in the build gate.
export default defineConfig({
  build: { target: 'es2015', minify: 'terser', terserOptions: { mangle: false } },
  plugins: [uni(nativeCompilerOptions()), compiledAppIdentity()]
})
