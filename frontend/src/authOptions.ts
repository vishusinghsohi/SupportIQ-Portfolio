import { useEffect, useState } from 'react'
import { api } from './api'

export function useAuthOptions() {
  const [options, setOptions] = useState<{ registration: boolean; password_recovery: boolean } | null>(null)
  useEffect(() => {
    let active = true
    void api.authOptions().then((value) => { if (active) setOptions(value) }).catch(() => {
      if (active) setOptions({ registration: false, password_recovery: false })
    })
    return () => { active = false }
  }, [])
  return options
}
