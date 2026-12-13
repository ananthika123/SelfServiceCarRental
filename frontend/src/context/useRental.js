import { createContext, useContext } from 'react'

export const RentalContext = createContext(null)

export function useRental() {
  const ctx = useContext(RentalContext)
  if (!ctx) {
    throw new Error('useRental must be used within a RentalProvider')
  }
  return ctx
}
