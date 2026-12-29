import {getCurrentInstance} from 'vue'

// Capture this native page during setup. uni-app's exported nextTick waits for
// every pending setData callback in the application, including a previous
// page whose host has already torn down its callback. A receipt must follow
// the actual current page flush, not an unrelated workbench's global queue.
export function usePageRenderTick() {
  const page = getCurrentInstance()?.proxy
  if (!page) throw new Error('A page render tick must be captured during setup.')
  return (after?: () => void) => page.$nextTick(after)
}
