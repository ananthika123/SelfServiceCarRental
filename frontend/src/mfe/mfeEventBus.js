/**
 * Lightweight browser CustomEvent bus for decoupled MFE communication.
 */

export function emitMfeEvent(name, detail = {}) {
  window.dispatchEvent(new CustomEvent(`fleetpass:${name}`, { detail }))
}

export function subscribeMfeEvent(name, handler) {
  const listener = (event) => handler(event.detail)
  window.addEventListener(`fleetpass:${name}`, listener)
  return () => window.removeEventListener(`fleetpass:${name}`, listener)
}
