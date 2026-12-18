// Thin wrapper over Telegram's Mini App API, with fallbacks for a plain browser (dev).
import type { WebApp } from 'telegram-web-app'
export const tg: WebApp | undefined = window.Telegram?.WebApp
const inTelegram = Boolean(tg?.initData)

/** Call once at startup: full height, and no swipe-down-to-close while scrolling. */
export function setupTelegram() {
  if (!tg) return
  tg.ready()
  tg.expand()
  if (tg.isVersionAtLeast('7.7')) tg.disableVerticalSwipes()
  // the panel has its own night-sky theme; match Telegram's header and bottom bar to it
  if (tg.isVersionAtLeast('6.1')) {
    tg.setHeaderColor(NIGHT)
    tg.setBackgroundColor(NIGHT)
  }
  if (tg.isVersionAtLeast('7.10')) tg.setBottomBarColor(NIGHT)
}

const NIGHT = '#1a1c25'

export const initData: string = tg?.initData || import.meta.env.VITE_INIT_DATA || ''



export function notify(kind: 'success' | 'error' | 'warning') {
  if (inTelegram) tg?.HapticFeedback.notificationOccurred(kind)
}

export function select() {
  if (inTelegram) tg?.HapticFeedback.selectionChanged()
}

/** Native confirm dialog in Telegram, window.confirm elsewhere. */
export function confirm(message: string): Promise<boolean> {
  return new Promise((resolve) => {
    if (inTelegram && tg?.isVersionAtLeast('6.2')) tg.showConfirm(message, resolve)
    else resolve(window.confirm(message))
  })
}

/** Show Telegram's back button while `active`, calling `onBack` when pressed. */
export function bindBackButton(active: boolean, onBack: () => void): () => void {
  if (!inTelegram || !tg) return () => {}
  if (!active) {
    tg.BackButton.hide()
    return () => {}
  }
  tg.BackButton.show()
  tg.BackButton.onClick(onBack)
  return () => {
    tg.BackButton.offClick(onBack)
    tg.BackButton.hide()
  }
}

/** Native alert in Telegram, window.alert elsewhere. */
export function alert(message: string): Promise<void> {
  return new Promise((resolve) => {
    if (inTelegram && tg?.isVersionAtLeast('6.2')) tg.showAlert(message, () => resolve())
    else {
      window.alert(message)
      resolve()
    }
  })
}
